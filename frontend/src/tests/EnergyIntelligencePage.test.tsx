import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import EnergyIntelligencePage from "../pages/EnergyIntelligencePage";
import { LocationWeatherProvider } from "../context/LocationWeatherContext";
import { api } from "../lib/api";
import type { EnergyAnalysisJobResponse } from "../types/energyAnalysis";

afterEach(() => {
  vi.restoreAllMocks();
});

function sampleJobSnapshot(overrides: Partial<EnergyAnalysisJobResponse> = {}): EnergyAnalysisJobResponse {
  return {
    job_id: "energy_test_01",
    status: "processing",
    error: null,
    user_details: {
      full_name: "Deekshith G",
      email: "deekshith@energix.test",
      building_type: "House",
      normalized_category: "Residential",
      occupants: 4,
      area_sqft: 1400,
      floor_area_m2: 130.06,
      location: "Bengaluru, IN",
      tariff_inr_per_kwh: 8,
      monthly_budget_inr: 4500,
    },
    csv_metadata: {
      filename: "sample_residential_1min_uci.csv",
      file_size_bytes: 1024,
      sampling_interval_seconds: 60,
      value_source_column: "energy_kwh",
      value_source_unit: "kWh",
      raw_rows: 1500,
      valid_rows: 1500,
      missing_values_count: 0,
      duplicate_timestamps_dropped: 0,
      imputed_intervals: 0,
      preview_rows: [{ timestamp_utc: "2026-01-01T00:00:00Z", energy_kwh: 1.2, temperature_c: null }],
    },
    steps: {
      forecasting: { status: "waiting", error: null },
      nilm: { status: "waiting", error: null },
      recommendations: { status: "waiting", error: null },
    },
    forecast_result: null,
    nilm_result: null,
    recommendation_result: null,
    summary: null,
    ...overrides,
  };
}

it("validates CSV errors, previews valid CSV, and renders progressive sequential XGBoost -> NILM -> Recommendation outputs", async () => {
  render(
    <LocationWeatherProvider token="tok-1">
      <EnergyIntelligencePage token="tok-1" defaultFullName="Deekshith G" defaultEmail="deekshith@energix.test" />
    </LocationWeatherProvider>
  );

  expect(screen.getByRole("heading", { name: "AI Energy Intelligence Dashboard" })).toBeInTheDocument();
  const fileInput = screen.getByLabelText("Upload electricity CSV") as HTMLInputElement;

  // 1. Invalid non-CSV rejected cleanly
  const badExtFile = new File(["hello"], "bad.txt", { type: "text/plain" });
  Object.defineProperty(badExtFile, "text", { value: async () => "hello" });
  fireEvent.change(fileInput, { target: { files: [badExtFile] } });
  expect(await screen.findByRole("alert")).toHaveTextContent(/Invalid file format/i);

  // 2. Missing columns CSV rejected cleanly
  const missingColFile = new File(["timestamp,voltage\n2026-01-01T00:00:00Z,230\n2026-01-01T01:00:00Z,231"], "bad_cols.csv", {
    type: "text/csv",
  });
  Object.defineProperty(missingColFile, "text", {
    value: async () => "timestamp,voltage\n2026-01-01T00:00:00Z,230\n2026-01-01T01:00:00Z,231",
  });
  fireEvent.change(fileInput, { target: { files: [missingColFile] } });
  expect(await screen.findByRole("alert")).toHaveTextContent(/Missing consumption column/i);

  // 3. Valid CSV displays filename, size, and preview rows
  const validCsvText =
    "timestamp_utc,energy_kwh\n2026-01-01T00:00:00Z,0.05\n2026-01-01T00:01:00Z,0.06\n2026-01-01T00:02:00Z,0.04\n";
  const validFile = new File([validCsvText], "home_meter.csv", { type: "text/csv" });
  Object.defineProperty(validFile, "text", { value: async () => validCsvText });
  fireEvent.change(fileInput, { target: { files: [validFile] } });
  expect(await screen.findByText("home_meter.csv")).toBeInTheDocument();
  expect(screen.getByText(/Rows: 3/)).toBeInTheDocument();

  // 4. Mock sequential polling: start -> Step 1 completed -> Step 2 + 3 completed
  const forecastPayload = {
    model_used: "universal_xgboost",
    history_hours_used: 24,
    seven_day_supported: false,
    seven_day_note: "7-day projection requires >=168h contiguous hourly history.",
    next_24h_total_kwh: 31.4,
    next_7d_total_kwh: null,
    expected_24h_bill_inr: 251.2,
    expected_monthly_kwh: 942.0,
    expected_monthly_bill_inr: 7536.0,
    trend: "increasing" as const,
    trend_delta_pct: 6.2,
    peak_period: { timestamp_utc: "2026-01-02T19:00:00Z", predicted_kwh: 2.8 },
    hourly_forecast: [{ timestamp_utc: "2026-01-02T00:00:00Z", predicted_kwh: 1.3, baseline_week_kwh: null, method: "universal_xgboost" }],
    daily_forecast: [{ date: "2026-01-02", predicted_kwh: 31.4, estimated_bill_inr: 251.2, is_recursive_projection: false }],
    historical_vs_forecast: [
      { timestamp_utc: "2026-01-01T23:00:00Z", actual_kwh: 1.1, predicted_kwh: null },
      { timestamp_utc: "2026-01-02T00:00:00Z", actual_kwh: null, predicted_kwh: 1.3 },
    ],
  };
  const nilmPayload = {
    eligible: true,
    status_code: "ELIGIBLE",
    capability_label: "Residential Circuit-Level Estimation (UCI ID 235)",
    is_measured: false,
    model_name: "nilm_seq2point_cnn_v1",
    supported_circuit_classes: ["kitchen_submeter", "laundry_submeter", "hvac_water_heater"],
    reasons: [],
    applicability_limitations: [],
    provenance_disclosure: "Circuit estimates (is_measured=false).",
    aggregate_energy_kwh: 30.0,
    disaggregated_energy_kwh: 18.0,
    unallocated_residual_kwh: 12.0,
    summary_by_circuit: [
      {
        appliance_type_code: "hvac_water_heater",
        display_name: "Electric Water Heater & Air Conditioner",
        appliance_id: null,
        user_confirmed: false,
        estimated_energy_kwh: 12.0,
        share_of_aggregate: 0.4,
        mean_power_w: 500,
        peak_power_w: 1950,
        active_intervals: 320,
        total_intervals: 1500,
        is_measured: false,
      },
    ],
    events: [],
    recommendations: [],
  };
  const recPayload = {
    recommendations: [
      {
        title: "Reduce Night-Time Base Load (Residential)",
        source: "domain_optimization_model",
        priority: "High" as const,
        reason: "Overnight mean exceeds daytime median.",
        suggested_change: "Use water-heater timer overnight.",
        recommended_schedule: "22:00 – 06:00 setback",
        estimated_monthly_saving_kwh: 85.0,
        estimated_monthly_saving_inr: 680.0,
        consumption_reduction_pct: 9.02,
      },
    ],
    high_consumption_warnings: [
      {
        appliance_type_code: "hvac_water_heater",
        display_name: "Electric Water Heater & Air Conditioner",
        share_pct: 40.0,
        estimated_energy_kwh: 12.0,
        peak_power_w: 1950,
        severity: "High" as const,
        message: "Electric Water Heater & Air Conditioner accounts for an estimated 40.0% of load.",
      },
    ],
    potential_monthly_saving_kwh: 85.0,
    potential_monthly_saving_inr: 680.0,
    potential_reduction_pct: 9.02,
    budget_status: "over_budget" as const,
    budget_variance_inr: 3036.0,
    per_occupant_daily_kwh: 7.85,
    per_sqft_monthly_kwh: 0.673,
    highest_consuming_segment: "Electric Water Heater & Air Conditioner (40.0% est.)",
    disclaimer: "Hypothetical estimates only.",
  };
  const summaryPayload = {
    total_historical_kwh: 30.0,
    analysis_span_days: 1.04,
    next_24h_forecast_kwh: 31.4,
    next_7d_forecast_kwh: null,
    highest_consuming_segment: "Electric Water Heater & Air Conditioner (40.0% est.)",
    estimated_monthly_bill_inr: 7536.0,
    monthly_budget_inr: 4500.0,
    budget_status: "over_budget",
    budget_variance_inr: 3036.0,
    potential_monthly_saving_kwh: 85.0,
    potential_monthly_saving_inr: 680.0,
    potential_reduction_pct: 9.02,
    efficiency_insights: ["Estimated monthly bill exceeds budget."],
  };

  vi.spyOn(api, "analyzeEnergy").mockResolvedValueOnce(
    sampleJobSnapshot({
      status: "processing",
      steps: {
        forecasting: { status: "processing", error: null },
        nilm: { status: "waiting", error: null },
        recommendations: { status: "waiting", error: null },
      },
    })
  );
  vi.spyOn(api, "getEnergyAnalysisJob")
    .mockResolvedValueOnce(
      sampleJobSnapshot({
        status: "processing",
        steps: {
          forecasting: { status: "completed", error: null },
          nilm: { status: "processing", error: null },
          recommendations: { status: "waiting", error: null },
        },
        forecast_result: forecastPayload,
      })
    )
    .mockResolvedValueOnce(
      sampleJobSnapshot({
        status: "completed",
        steps: {
          forecasting: { status: "completed", error: null },
          nilm: { status: "completed", error: null },
          recommendations: { status: "completed", error: null },
        },
        forecast_result: forecastPayload,
        nilm_result: nilmPayload,
        recommendation_result: recPayload,
        summary: summaryPayload,
      })
    );

  fireEvent.click(screen.getByRole("button", { name: /ANALYZE ENERGY CONSUMPTION/i }));

  // Sections 1-5 appear dynamically in sequential visual order (1..5) on the same page
  await waitFor(() => expect(screen.getByText("Section 4: XGBoost Energy Consumption Forecast")).toBeInTheDocument(), {
    timeout: 4000,
  });
  await waitFor(() => expect(screen.getByText("Section 2: Final Energy Intelligence Summary")).toBeInTheDocument(), {
    timeout: 4000,
  });
  const sec1 = screen.getByText("Section 1: Personalized AI Energy Recommendations");
  const sec2 = screen.getByText("Section 2: Final Energy Intelligence Summary");
  const sec3 = screen.getByText("Section 3: Submitted User & Building Profile");
  const sec4 = screen.getByText("Section 4: XGBoost Energy Consumption Forecast");
  const sec5 = screen.getByText("Section 5: NILM Appliance-Level Circuit Disaggregation");
  expect(sec1).toBeInTheDocument();
  expect(sec2).toBeInTheDocument();
  expect(sec3).toBeInTheDocument();
  expect(sec4).toBeInTheDocument();
  expect(sec5).toBeInTheDocument();
  // Verify top-to-bottom DOM order: Section 1 -> Section 2 -> Section 3 -> Section 4 -> Section 5
  expect(sec1.compareDocumentPosition(sec2) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(sec2.compareDocumentPosition(sec3) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(sec3.compareDocumentPosition(sec4) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(sec4.compareDocumentPosition(sec5) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText("Reduce Night-Time Base Load (Residential)")).toBeInTheDocument();
  expect(screen.getAllByText(/31\.40 kWh/)).toHaveLength(2);
});

it("displays Failed step error cleanly and leaves downstream steps Waiting without rendering downstream sections", async () => {
  render(
    <LocationWeatherProvider token="tok-1">
      <EnergyIntelligencePage token="tok-1" defaultFullName="Deekshith G" defaultEmail="deekshith@energix.test" />
    </LocationWeatherProvider>
  );

  const fileInput = screen.getByLabelText("Upload electricity CSV") as HTMLInputElement;
  const csvTxt = "timestamp,kwh\n2026-01-01T00:00:00Z,1.1\n2026-01-01T01:00:00Z,1.2\n";
  const f = new File([csvTxt], "ok.csv", { type: "text/csv" });
  Object.defineProperty(f, "text", { value: async () => csvTxt });
  fireEvent.change(fileInput, { target: { files: [f] } });
  expect(await screen.findByText("ok.csv")).toBeInTheDocument();

  vi.spyOn(api, "analyzeEnergy").mockResolvedValueOnce(sampleJobSnapshot({ status: "processing" }));
  vi.spyOn(api, "getEnergyAnalysisJob").mockResolvedValueOnce(
    sampleJobSnapshot({
      status: "failed",
      error: "Step 2 (NILM) failed: model checkpoint corrupted.",
      steps: {
        forecasting: { status: "completed", error: null },
        nilm: { status: "failed", error: "model checkpoint corrupted." },
        recommendations: { status: "waiting", error: null },
      },
    })
  );

  fireEvent.click(screen.getByRole("button", { name: /ANALYZE ENERGY CONSUMPTION/i }));
  expect(await screen.findByText("model checkpoint corrupted.")).toBeInTheDocument();
  expect(screen.queryByText("Section 1: Personalized AI Energy Recommendations")).not.toBeInTheDocument();
});
