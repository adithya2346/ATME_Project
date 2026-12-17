import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import App from "../App";
import LiveReplayPage from "../pages/LiveReplayPage";
import { api } from "../lib/api";

describe("Task 19 frontend hardening", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("does not keep unused @tanstack/react-query in package.json", () => {
    const pkg = JSON.parse(readFileSync(path.resolve(__dirname, "../../package.json"), "utf-8"));
    expect(pkg.dependencies?.["@tanstack/react-query"]).toBeUndefined();
  });

  it("surfaces partial building load failures as alerts instead of 'no data'", async () => {
    vi.spyOn(api, "me").mockResolvedValue({
      actor_id: "u1",
      org_id: "org1",
      role: "owner",
      credential_type: "cookie_jwt",
      email: "owner@test.local",
      full_name: "Owner",
    });
    vi.spyOn(api, "dbHealth").mockResolvedValue({ database: "postgresql", status: "ok", buildings: 1, readings: 0 });
    vi.spyOn(api, "historicalMetrics").mockResolvedValue({ mape: 5, baseline_mape: 8 });
    vi.spyOn(api, "listBuildings").mockResolvedValue({
      organization_id: "org1",
      buildings: [
        {
          building_id: "B1",
          organization_id: "org1",
          display_name: "Alpha Building",
          building_category: "Commercial",
          building_subcategory: null,
          timezone: "UTC",
          floor_area_m2: 1000,
          model_applicable: true,
          forecasting_level: 2,
          history_hours: 200,
        },
      ],
    });
    vi.spyOn(api, "listMeters").mockResolvedValue({ meters: [] });
    vi.spyOn(api, "getDatasets").mockResolvedValue({ datasets: [] });
    vi.spyOn(api, "getModels").mockResolvedValue({ models: [] });
    vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });
    vi.spyOn(api, "getReadings").mockRejectedValue(new Error("Readings query failed 500"));
    vi.spyOn(api, "latestForecast").mockResolvedValue({
      building_id: "B1",
      run_id: "r1",
      model_id: "m1",
      version: 1,
      forecast_origin_utc: "2026-01-01T00:00:00Z",
      degraded: false,
      status: "completed",
      points: [],
    });
    vi.spyOn(api, "personalizationStatus").mockResolvedValue({ building_id: "B1", eligibility: {}, personalized_registry: null });
    vi.spyOn(api, "industrialAnalytics").mockResolvedValue({});
    vi.spyOn(api, "getAnomalies").mockRejectedValue(new Error("Anomalies service timeout"));
    vi.spyOn(api, "getRecommendations").mockResolvedValue({
      building_id: "B1",
      building_category: "Commercial",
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
      disclaimer: "Estimated",
    });
    vi.spyOn(api, "nilmEligibility").mockResolvedValue({
      building_id: "B1",
      eligible: false,
      status_code: "DOMAIN_INCOMPATIBLE",
      building_domain: "commercial",
      sampling_interval_seconds: 3600,
      reasons: [],
      provenance_disclosure: "Circuit estimates only.",
    });
    vi.spyOn(api, "nilmLatest").mockResolvedValue({});
    vi.spyOn(api, "nilmMetrics").mockResolvedValue({});
    vi.spyOn(api, "listAppliances").mockResolvedValue({ appliances: [], supported_catalog: [] });

    render(<App />);

    const alerts = await screen.findAllByRole("alert");
    const combinedText = alerts.map((a) => a.textContent || "").join(" ");
    expect(combinedText).toMatch(/Readings query failed 500/i);
    expect(combinedText).toMatch(/Anomalies service timeout/i);
  });

  it("LiveReplayPage uses session role without server API key prompt and stops polling on unmount", async () => {
    vi.useFakeTimers();
    const liveSpy = vi.spyOn(api, "realtimeStatus").mockResolvedValue({ status: "idle" });
    const replaySpy = vi.spyOn(api, "replayStatus").mockResolvedValue({
      playback_state: "running",
      simulated_time_utc: "2017-12-02T05:00:00Z",
      hours_replayed: 5,
      total_hours: 744,
    });
    vi.spyOn(api, "realtimeRollingMetrics").mockResolvedValue(null as unknown as Record<string, unknown>);

    const { unmount } = render(<LiveReplayPage token="tok" userRole="owner" />);
    expect(screen.queryByPlaceholderText(/ENERGIX_API_KEY/i)).toBeNull();
    expect(screen.queryByText(/X-API-Key/i)).toBeNull();

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    const initialCalls = replaySpy.mock.calls.length;

    await act(async () => {
      vi.advanceTimersByTime(3500);
      await Promise.resolve();
    });
    expect(replaySpy.mock.calls.length).toBeGreaterThan(initialCalls);

    const callsBeforeUnmount = replaySpy.mock.calls.length;
    unmount();

    await act(async () => {
      vi.advanceTimersByTime(5000);
      await Promise.resolve();
    });
    expect(replaySpy.mock.calls.length).toBe(callsBeforeUnmount);
    expect(liveSpy).toHaveBeenCalled();
  });

  it("LiveReplayPage disables replay mutation controls for viewer role", async () => {
    vi.spyOn(api, "realtimeStatus").mockResolvedValue({ status: "idle" });
    vi.spyOn(api, "replayStatus").mockResolvedValue({
      playback_state: "paused",
      simulated_time_utc: "2017-12-02T00:00:00Z",
      hours_replayed: 0,
      total_hours: 744,
    });
    vi.spyOn(api, "realtimeRollingMetrics").mockResolvedValue(null as unknown as Record<string, unknown>);

    render(<LiveReplayPage token="tok" userRole="viewer" />);
    await waitFor(() => expect(screen.getByRole("button", { name: /Start Replay/i })).toBeDisabled());
    expect(screen.getByRole("button", { name: /Pause/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Reset Replay/i })).toBeDisabled();
  });
});
