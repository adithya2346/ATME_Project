import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, api } from "../lib/api";

afterEach(() => {
  localStorage.clear();
  window.history.replaceState({}, "", "/");
  vi.restoreAllMocks();
});

function stubWorkspaceCommon() {
  vi.spyOn(api, "me").mockResolvedValue({
    actor_id: "u1",
    org_id: "org1",
    role: "owner",
    credential_type: "cookie_jwt",
    email: "lead@energix.test",
    full_name: "Resilience Tester",
  });
  vi.spyOn(api, "dbHealth").mockResolvedValue({ database: "postgresql", status: "ok", buildings: 2, readings: 500 });
  vi.spyOn(api, "historicalMetrics").mockResolvedValue({ mape: 9.67, baseline_mape: 11.89 });
  vi.spyOn(api, "listMeters").mockResolvedValue({ meters: [] });
  vi.spyOn(api, "getDatasets").mockResolvedValue({ datasets: [] });
  vi.spyOn(api, "getModels").mockResolvedValue({ models: [] });
  vi.spyOn(api, "personalizationStatus").mockResolvedValue({ building_id: "B1", eligibility: {}, personalized_registry: null });
  vi.spyOn(api, "industrialAnalytics").mockResolvedValue({});
  vi.spyOn(api, "getAnomalies").mockResolvedValue({ building_id: "B1", count: 0, anomalies: [] });
  vi.spyOn(api, "getRecommendations").mockResolvedValue({
    building_id: "B1",
    building_category: "Education",
    tariff_summary: {
      tariff_type: "flat",
      currency: "INR",
      flat_rate_per_kwh: 8,
      peak_rate_per_kwh: null,
      offpeak_rate_per_kwh: null,
      carbon_factor_kg_per_kwh: 0.71,
      assumption_source: "Default",
    },
    recommendations: [],
    disclaimer: "Estimates",
  });
  vi.spyOn(api, "nilmEligibility").mockResolvedValue({
    building_id: "B1",
    eligible: false,
    status_code: "NOT_ELIGIBLE",
    building_domain: "Education",
    sampling_interval_seconds: 3600,
    reasons: [],
    provenance_disclosure: "",
  });
  vi.spyOn(api, "nilmLatest").mockRejectedValue(new Error("None"));
  vi.spyOn(api, "nilmMetrics").mockResolvedValue({});
  vi.spyOn(api, "listAppliances").mockResolvedValue({ appliances: [], supported_catalog: [] });
}

it("survives partial org list failures (Promise.allSettled) and retries cleanly", async () => {
  stubWorkspaceCommon();
  vi.spyOn(api, "listBuildings").mockResolvedValue({
    organization_id: "org1",
    buildings: [
      {
        building_id: "B1",
        organization_id: "org1",
        display_name: "Building One",
        building_category: "Education",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 1000,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 200,
      },
    ],
  });
  const tariffSpy = vi
    .spyOn(api, "getTariffs")
    .mockRejectedValueOnce(new Error("Tariff DB timeout"))
    .mockResolvedValueOnce({ tariffs: [] });
  vi.spyOn(api, "getReadings").mockResolvedValue({ building_id: "B1", count: 0, readings: [] });
  vi.spyOn(api, "latestForecast").mockRejectedValue(new Error("No forecast yet"));

  render(<App />);

  expect(await screen.findByText(/Partial workspace sync:.*Tariff DB timeout/i)).toBeInTheDocument();
  expect(screen.getByLabelText("Active facility")).toHaveValue("B1");

  fireEvent.click(screen.getByRole("button", { name: "Retry Sync" }));
  await waitFor(() => expect(tariffSpy).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByText(/Partial workspace sync:/i)).not.toBeInTheDocument());
});

it("aborts slow previous building fetch on rapid switch and prevents stale data overwrite", async () => {
  stubWorkspaceCommon();
  vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });
  vi.spyOn(api, "listBuildings").mockResolvedValue({
    organization_id: "org1",
    buildings: [
      {
        building_id: "B1",
        organization_id: "org1",
        display_name: "Alpha Tower",
        building_category: "Commercial",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 500,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 200,
      },
      {
        building_id: "B2",
        organization_id: "org1",
        display_name: "Beta Home",
        building_category: "Residential",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 140,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 200,
      },
    ],
  });

  let b1Signal: AbortSignal | undefined;
  let resolveB1!: (v: { building_id: string; count: number; readings: Array<{ timestamp_utc: string; energy_kwh: number; average_power_kw: number | null; temperature_c: number | null; source: string; provenance_class: string; quality_flag: string; revision: number }> }) => void;
  vi.spyOn(api, "getReadings").mockImplementation((_tok, bid, _lim, signal) => {
    if (bid === "B1") {
      b1Signal = signal;
      return new Promise((res) => {
        resolveB1 = res;
      });
    }
    return Promise.resolve({
      building_id: "B2",
      count: 1,
      readings: [
        {
          timestamp_utc: "2026-02-01T10:00:00Z",
          energy_kwh: 42.5,
          average_power_kw: 42.5,
          temperature_c: 22,
          source: "live",
          provenance_class: "historical_data",
          quality_flag: "ok",
          revision: 1,
        },
      ],
    });
  });
  vi.spyOn(api, "latestForecast").mockRejectedValue(new Error("None"));

  render(<App />);
  const select = await screen.findByLabelText("Active facility");
  expect(select).toHaveValue("B1");

  // Rapidly switch to B2 before B1 finishes
  fireEvent.change(select, { target: { value: "B2" } });
  expect(b1Signal?.aborted).toBe(true);
  expect(await screen.findByText(/42\.5 kWh/)).toBeInTheDocument();

  // Late B1 resolution must NOT overwrite B2's reading
  resolveB1({
    building_id: "B1",
    count: 1,
    readings: [
      {
        timestamp_utc: "2026-02-01T10:00:00Z",
        energy_kwh: 999.9,
        average_power_kw: 999.9,
        temperature_c: 22,
        source: "live",
        provenance_class: "historical_data",
        quality_flag: "ok",
        revision: 1,
      },
    ],
  });
  await new Promise((r) => setTimeout(r, 30));
  expect(screen.getByText(/42\.5 kWh/)).toBeInTheDocument();
  expect(screen.queryByText(/999\.9 kWh/)).not.toBeInTheDocument();
});

it("logs out cleanly to Sign In when a mid-session request returns HTTP 401", async () => {
  stubWorkspaceCommon();
  vi.spyOn(api, "listBuildings").mockRejectedValue(new ApiError(401, "Session expired"));
  vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });

  render(<App />);
  expect(await screen.findByRole("button", { name: "Access Live Platform" })).toBeInTheDocument();
});
