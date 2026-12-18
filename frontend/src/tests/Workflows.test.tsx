import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import LiveReplayPage from "../pages/LiveReplayPage";
import InsightsPage from "../pages/InsightsPage";
import { api } from "../lib/api";

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

it("displays guided onboarding checklist, navigates tabs, and clears session on sign out", async () => {
  vi.spyOn(api, "me").mockResolvedValue({
    actor_id: "u1",
    org_id: "org1",
    role: "owner",
    credential_type: "cookie_jwt",
    email: "lead@energix.test",
    full_name: "Deekshith",
  });
  vi.spyOn(api, "dbHealth").mockResolvedValue({ database: "postgresql", status: "ok", buildings: 1, readings: 240 });
  vi.spyOn(api, "historicalMetrics").mockResolvedValue({ mape: 9.673, baseline_mape: 11.887 });
  vi.spyOn(api, "listBuildings").mockResolvedValue({
    organization_id: "org1",
    buildings: [
      {
        building_id: "B1",
        organization_id: "org1",
        display_name: "Hog Casandra",
        building_category: "Education",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 1200,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 240,
      },
    ],
  });
  vi.spyOn(api, "listMeters").mockResolvedValue({ meters: [] });
  vi.spyOn(api, "getDatasets").mockResolvedValue({ datasets: [] });
  vi.spyOn(api, "getModels").mockResolvedValue({ models: [] });
  vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });
  vi.spyOn(api, "getReadings").mockResolvedValue({ building_id: "B1", count: 0, readings: [] });
  vi.spyOn(api, "latestForecast").mockRejectedValue(new Error("No forecast yet"));
  vi.spyOn(api, "personalizationStatus").mockResolvedValue({ building_id: "B1", eligibility: {}, personalized_registry: null });
  vi.spyOn(api, "industrialAnalytics").mockResolvedValue({});
  vi.spyOn(api, "getAnomalies").mockResolvedValue({ building_id: "B1", count: 0, anomalies: [] });
  vi.spyOn(api, "getRecommendations").mockResolvedValue({
    building_id: "B1",
    building_category: "Education",
    tariff_summary: { tariff_type: "flat", currency: "INR", flat_rate_per_kwh: 8, peak_rate_per_kwh: null, offpeak_rate_per_kwh: null, carbon_factor_kg_per_kwh: 0.71, assumption_source: "Default" },
    recommendations: [],
    disclaimer: "Illustrative estimates",
  });
  vi.spyOn(api, "nilmEligibility").mockResolvedValue({ building_id: "B1", eligible: false, status_code: "NOT_ELIGIBLE", building_domain: "Education", sampling_interval_seconds: 3600, reasons: [], provenance_disclosure: "" });
  vi.spyOn(api, "nilmLatest").mockRejectedValue(new Error("None"));
  vi.spyOn(api, "nilmMetrics").mockResolvedValue({});
  vi.spyOn(api, "listAppliances").mockResolvedValue({ appliances: [], supported_catalog: [] });
  const logoutSpy = vi.spyOn(api, "logout").mockResolvedValue({ status: "logged_out" });

  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Setup guide" }));
  expect(await screen.findByText("Quick-Start Guide")).toBeInTheDocument();
  expect(await screen.findByText(/9\.673%/, {}, { timeout: 4000 })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await waitFor(() => expect(logoutSpy).toHaveBeenCalledWith("cookie:org1:u1"));
  expect(localStorage.getItem("energix_session")).toBeNull();
  expect(await screen.findByRole("button", { name: "Access Live Platform" })).toBeInTheDocument();
});

it("renders simulation replay controls and handles anomaly acknowledgment", async () => {
  vi.spyOn(api, "realtimeStatus").mockResolvedValue({ mode: "live", status: "idle" });
  vi.spyOn(api, "replayStatus").mockResolvedValue({
    playback_state: "paused",
    simulated_time_utc: "2017-12-01T00:00:00Z",
    hours_replayed: 24,
    total_hours: 744,
  });
  vi.spyOn(api, "realtimeRollingMetrics").mockResolvedValue({ matched_points: 24, lightgbm_mape: 9.8 });
  const stepSpy = vi.spyOn(api, "replayControl").mockResolvedValue({
    playback_state: "paused",
    simulated_time_utc: "2017-12-02T00:00:00Z",
    hours_replayed: 48,
    total_hours: 744,
  });

  render(<LiveReplayPage />);
  expect(await screen.findByText("SIMULATION REPLAY")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Step \+24h/ }));
  await waitFor(() => expect(stepSpy).toHaveBeenCalledWith("step", { steps: 24 }, ""));

  const ackSpy = vi.spyOn(api, "updateAnomalyStatus").mockResolvedValue({ investigation_status: "acknowledged" });
  const refreshSpy = vi.fn().mockResolvedValue(undefined);
  render(
    <InsightsPage
      token="tok-1"
      section="anomalies"
      selectedBuilding={{
        building_id: "B1",
        organization_id: "org1",
        display_name: "B1",
        building_category: "Commercial",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 1000,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 240,
      }}
      anomalies={[
        {
          id: 42,
          timestamp: "2026-02-01T10:00:00Z",
          severity: "high",
          observed_value: 480,
          expected_value: 120,
          detection_method: "mad_spike",
          anomaly_class: "operational_spike",
          supporting_explanation: "4x median spike",
          data_quality: "ok",
          investigation_status: "open",
        },
      ]}
      recs={null}
      industrial={null}
      onRefreshBuilding={refreshSpy}
    />
  );
  fireEvent.click(screen.getByRole("button", { name: "acknowledged" }));
  await waitFor(() => expect(ackSpy).toHaveBeenCalledWith("tok-1", "B1", 42, { investigation_status: "acknowledged" }));
  expect(refreshSpy).toHaveBeenCalled();
});
