import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import AppliancesPage from "../pages/AppliancesPage";
import BuildingsAndMetersPage from "../pages/BuildingsAndMetersPage";
import ConsumptionPage from "../pages/ConsumptionPage";
import ForecastPage from "../pages/ForecastPage";
import InsightsPage from "../pages/InsightsPage";
import LiveReplayPage from "../pages/LiveReplayPage";
import ModelsPage from "../pages/ModelsPage";
import OverviewPage from "../pages/OverviewPage";
import ReportsPage from "../pages/ReportsPage";
import SettingsPage from "../pages/SettingsPage";
import { api, type V1Building } from "../lib/api";

afterEach(() => {
  vi.restoreAllMocks();
});

const SAMPLE_BUILDING: V1Building = {
  building_id: "B_IST",
  organization_id: "org1",
  display_name: "ATME Block A",
  building_category: "Education",
  building_subcategory: "University",
  timezone: "Asia/Kolkata",
  floor_area_m2: 2400,
  model_applicable: true,
  forecasting_level: 2,
  history_hours: 720,
};

function assertAllFormControlsLabeled(container: HTMLElement) {
  const unlabeled = Array.from(container.querySelectorAll("input, select, textarea")).filter((el) => {
    const htmlEl = el as HTMLInputElement;
    if (htmlEl.type === "hidden") return false;
    const aria = el.getAttribute("aria-label") || el.getAttribute("aria-labelledby");
    const wrapped = el.closest("label");
    const byFor = el.id ? container.querySelector(`label[for="${el.id}"]`) : null;
    return !aria && !wrapped && !byFor;
  });
  expect(unlabeled.map((u) => u.outerHTML)).toEqual([]);
}

it("renders semantic h1 headings and labelled controls across every primary workspace page", () => {
  vi.spyOn(api, "historicalCatalog").mockResolvedValue({ datasets: [], external_blocked: [], canonical_archive_available: false });
  vi.spyOn(api, "modelsComparison").mockResolvedValue({});
  vi.spyOn(api, "listJobs").mockResolvedValue({ jobs: [] });
  vi.spyOn(api, "realtimeStatus").mockResolvedValue({ status: "idle" });
  vi.spyOn(api, "replayStatus").mockResolvedValue({ playback_state: "paused", simulated_time_utc: "2017-12-01T00:00:00Z", hours_replayed: 0, total_hours: 744 });
  vi.spyOn(api, "realtimeRollingMetrics").mockRejectedValue(new Error("none"));

  // Overview
  const r1 = render(
    <OverviewPage
      selectedBuilding={SAMPLE_BUILDING}
      readings={[]}
      forecast={null}
      histMetrics={{ mape: 0.4, baseline_mape: 0.8 }}
      loadingForecast={false}
      onGenerateForecast={vi.fn()}
      onOpenBuildings={vi.fn()}
    />
  );
  expect(r1.container.querySelectorAll("h1")).toHaveLength(1);
  expect(screen.getByRole("meter", { name: /LightGBM Model error/i })).toBeInTheDocument();
  r1.unmount();

  // Buildings & Meters (F-04 labels + F-12 meters table)
  const r2 = render(
    <BuildingsAndMetersPage
      token="tok"
      buildings={[SAMPLE_BUILDING]}
      selectedBuilding={SAMPLE_BUILDING}
      meters={[{ meter_id: "MTR_01", building_id: "B_IST", sampling_interval_seconds: 3600, unit: "kwh", ingestion_method: "api_json" }]}
      onSelectBuilding={vi.fn()}
      onRefreshAll={vi.fn()}
    />
  );
  expect(r2.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r2.container);
  expect(screen.getByText("MTR_01")).toBeInTheDocument();
  r2.unmount();

  // Forecasting
  const r3 = render(
    <ForecastPage
      token="tok"
      selectedBuilding={SAMPLE_BUILDING}
      readings={[]}
      forecast={null}
      forecastMsg={null}
      personalization={null}
      onRefreshBuilding={vi.fn()}
      onGenerateForecast={vi.fn()}
    />
  );
  expect(r3.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r3.container);
  r3.unmount();

  // Savings (F-07 preserves foreign currency without INR conversion) & Industrial structured KPIs (F-10)
  const r4 = render(
    <InsightsPage
      token="tok"
      section="optimization"
      selectedBuilding={SAMPLE_BUILDING}
      anomalies={[]}
      recs={{
        building_id: "B_IST",
        building_category: "Education",
        tariff_summary: { tariff_type: "flat", currency: "USD", flat_rate_per_kwh: 0.15, peak_rate_per_kwh: null, offpeak_rate_per_kwh: null, carbon_factor_kg_per_kwh: 0.4, assumption_source: "US grid" },
        recommendations: [{
          rule_key: "night_baseload",
          title: "Trim Overnight HVAC",
          domain: "Education",
          formula: "base * 0.2",
          analysis_window_days: 30,
          estimated_energy_saving_kwh: 300,
          estimated_daily_saving_kwh: 10,
          estimated_cost_saving: 45,
          currency: "USD",
          estimated_co2_kg: 120,
          reason: "High idle base",
        }],
        disclaimer: "Illustrative",
      }}
      industrial={null}
      onRefreshBuilding={vi.fn()}
    />
  );
  expect(r4.container.querySelectorAll("h1")).toHaveLength(1);
  expect(screen.getByText(/\$45\.00|USD\s?45\.00/)).toBeInTheDocument();
  expect(screen.queryByText(/₹/)).not.toBeInTheDocument();
  r4.unmount();

  const r5 = render(
    <InsightsPage
      token="tok"
      section="industrial"
      selectedBuilding={SAMPLE_BUILDING}
      anomalies={[]}
      recs={null}
      industrial={{ total_kwh: 5120.5, peak_kw: 240.2, load_factor: 0.72, off_shift_share_pct: 18.4 }}
      onRefreshBuilding={vi.fn()}
    />
  );
  expect(r5.container.querySelectorAll("h1")).toHaveLength(1);
  expect(screen.getByText("Developer View — Raw Industrial Payload JSON")).toBeInTheDocument();
  expect(screen.getByText("72.0%")).toBeInTheDocument();
  r5.unmount();

  // Circuit NILM (F-04, F-10)
  const r6 = render(
    <AppliancesPage
      token="tok"
      selectedBuilding={SAMPLE_BUILDING}
      nilmEligibility={null}
      nilmLatest={{ aggregate_energy_kwh: 10, disaggregated_energy_kwh: 4, unallocated_residual_kwh: 6, summary_by_circuit: [] }}
      nilmMetrics={null}
      appliances={[]}
      onRefreshBuilding={vi.fn()}
    />
  );
  expect(r6.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r6.container);
  expect(screen.getByText("Developer View — Raw NILM Run JSON")).toBeInTheDocument();
  r6.unmount();

  // Consumption & Reports
  const r7 = render(<ConsumptionPage token="tok" buildingId="B_IST" />);
  expect(r7.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r7.container);
  r7.unmount();

  const r8 = render(<ReportsPage token="tok" buildingId="B_IST" />);
  expect(r8.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r8.container);
  r8.unmount();

  // Live Replay, Models, Settings
  const r9 = render(<LiveReplayPage />);
  expect(r9.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r9.container);
  r9.unmount();

  const r10 = render(<ModelsPage token="tok" userRole="owner" models={[]} datasets={[]} onRefreshAll={vi.fn()} />);
  expect(r10.container.querySelectorAll("h1")).toHaveLength(1);
  r10.unmount();

  const r11 = render(
    <SettingsPage
      token="tok"
      user={{ id: "u", email: "u@e.test", full_name: "U", org_id: "o", role: "owner" }}
      selectedBuilding={SAMPLE_BUILDING}
      tariffs={[]}
      onRefreshAll={vi.fn()}
    />
  );
  expect(r11.container.querySelectorAll("h1")).toHaveLength(1);
  assertAllFormControlsLabeled(r11.container);
  r11.unmount();
});
