import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import EnergyIntelligencePage from "../pages/EnergyIntelligencePage";
import { LocationWeatherProvider } from "../context/LocationWeatherContext";
import { VirtualMeterProvider } from "../context/VirtualMeterContext";
import { APPLIANCE_CATALOGUE } from "../features/myAppliances/catalogue";
import { saveMyAppliancesToStorage } from "../features/myAppliances/storage";

function seedTestAppliances(scope = "live-ei-test") {
  const devices = APPLIANCE_CATALOGUE.slice(0, 4).map((a) => ({
    catalogueId: a.id,
    quantity: 1,
    roomId: a.defaultRoomId,
    ratedPowerW: 500,
  }));
  saveMyAppliancesToStorage(devices, scope);
}

function createDeferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function renderLiveEnergyIntelligence() {
  seedTestAppliances();
  return render(
    <LocationWeatherProvider token="tok-live">
      <VirtualMeterProvider accountScope="live-ei-test">
        <EnergyIntelligencePage token="tok-live" defaultFullName="Test User" defaultEmail="test@energix.test" />
      </VirtualMeterProvider>
    </LocationWeatherProvider>,
  );
}

const SAMPLE_STEP1 = {
  step: "forecasting",
  source: "virtual_smart_meter",
  readings_count: 14,
  window_start_utc: "2026-12-18T00:00:00Z",
  window_end_utc: "2026-12-18T00:02:00Z",
  completed_at_utc: "2026-12-18T00:02:05Z",
  result: {
    model_name: "cold_start_diurnal_prior",
    history_hours_observed: 1,
    current_power_kw: 1.5,
    predicted_next_hour_kwh: 1.62,
    predicted_24h_total_kwh: 28.4,
    trend: "rising",
    points: [
      { timestamp_utc: "2026-12-18T01:00:00Z", predicted_kwh: 1.62, method: "cold_start" },
      { timestamp_utc: "2026-12-18T02:00:00Z", predicted_kwh: 1.48, method: "cold_start" },
    ],
  },
};

const SAMPLE_STEP2 = {
  step: "nilm",
  source: "virtual_smart_meter",
  readings_count: 14,
  window_start_utc: "2026-12-18T00:00:00Z",
  window_end_utc: "2026-12-18T00:02:00Z",
  completed_at_utc: "2026-12-18T00:02:08Z",
  result: {
    model_name: "nilm_seq2point_cnn_v1",
    model_version: "1.0",
    points_analyzed: 3,
    aggregate_energy_kwh: 0.25,
    disaggregated_energy_kwh: 0.19,
    unallocated_residual_kwh: 0.06,
    comparison: [
      {
        circuit_code: "kitchen_submeter",
        display_name: "Kitchen Submeter",
        ai_predicted_power_w: 420,
        ai_predicted_state: "ON",
        simulator_actual_power_w: 500,
        simulator_actual_state: "ON",
        active_simulator_appliances: ["Refrigerator"],
        is_measured: false,
      },
    ],
  },
};

const SAMPLE_STEP3 = {
  step: "anomaly",
  source: "virtual_smart_meter",
  readings_count: 14,
  window_start_utc: "2026-12-18T00:00:00Z",
  window_end_utc: "2026-12-18T00:02:00Z",
  completed_at_utc: "2026-12-18T00:02:11Z",
  result: {
    status: "normal",
    anomaly_detected: false,
    anomaly_score: 0.1124,
    timestamp: "2026-12-18T00:02:00Z",
    possible_cause: "Normal operating variance within historical simulator baseline.",
    alerts_count: 0,
    recent_alerts: [],
  },
};

describe("Phase 6: Energy Intelligence Live Smart Meter Sequential Pipeline", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("blocks execution until minimum 10-reading window is satisfied", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/virtual-meter/health")) {
          return new Response(
            JSON.stringify({
              status: "connected",
              source: "virtual_smart_meter",
              stored_readings: 4,
              min_window_readings: 10,
              latest_timestamp: null,
              websocket_supported: true,
            }),
            { status: 200 },
          );
        }
        return new Response("{}", { status: 200 });
      }),
    );

    renderLiveEnergyIntelligence();
    fireEvent.click(screen.getByRole("button", { name: "Live Smart Meter" }));

    expect(await screen.findByText(/Waiting for minimum live window/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /RUN AI ANALYSIS/i })).toBeDisabled();
  });

  it("executes Forecasting -> NILM -> Anomaly strictly sequentially and renders results progressively on the same page", async () => {
    const d1 = createDeferred<Response>();
    const d2 = createDeferred<Response>();
    const d3 = createDeferred<Response>();
    const calls: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/virtual-meter/health")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                status: "connected",
                source: "virtual_smart_meter",
                stored_readings: 14,
                min_window_readings: 10,
                latest_timestamp: "2026-12-18T00:02:00Z",
                websocket_supported: true,
              }),
              { status: 200 },
            ),
          );
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/forecasting")) {
          calls.push("forecasting");
          return d1.promise;
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/nilm")) {
          calls.push("nilm");
          return d2.promise;
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/anomaly")) {
          calls.push("anomaly");
          return d3.promise;
        }
        return Promise.resolve(new Response(JSON.stringify({ accepted: true }), { status: 200 }));
      }),
    );

    renderLiveEnergyIntelligence();
    fireEvent.click(screen.getByRole("button", { name: "Live Smart Meter" }));

    const runBtn = await screen.findByRole("button", { name: /RUN AI ANALYSIS/i });
    await waitFor(() => expect(runBtn).toBeEnabled());

    fireEvent.click(runBtn);

    // Step 1 running; Step 2 & 3 MUST NOT have been called yet
    await waitFor(() => expect(calls).toEqual(["forecasting"]));
    expect(screen.getByRole("button", { name: /Cancel Run/i })).toBeInTheDocument();

    // Complete Step 1 -> Forecast renders immediately, Step 2 starts
    d1.resolve(new Response(JSON.stringify(SAMPLE_STEP1), { status: 200 }));
    expect(await screen.findByText(/01 · Energy Forecasting Result/i)).toBeInTheDocument();
    expect(screen.getByText(/28.40/)).toBeInTheDocument();
    await waitFor(() => expect(calls).toEqual(["forecasting", "nilm"]));

    // Complete Step 2 -> NILM renders immediately (estimated, non-measured), Step 3 starts
    d2.resolve(new Response(JSON.stringify(SAMPLE_STEP2), { status: 200 }));
    expect(await screen.findByText(/02 · NILM Appliance Disaggregation/i)).toBeInTheDocument();
    expect(screen.getByText(/Estimated \(non-measured\)/i)).toBeInTheDocument();
    await waitFor(() => expect(calls).toEqual(["forecasting", "nilm", "anomaly"]));

    // Complete Step 3 -> Anomaly card + Sections 1 & 2 render at top on same page
    d3.resolve(new Response(JSON.stringify(SAMPLE_STEP3), { status: 200 }));
    expect(await screen.findByText(/03 · Anomaly Detection Result/i)).toBeInTheDocument();
    expect(screen.getByText(/0.1124/)).toBeInTheDocument();

    const sec1 = screen.getByText("Section 1: Personalized AI Energy Recommendations");
    const sec2 = screen.getByText("Section 2: Final Energy Intelligence Summary");
    const sec3 = screen.getByText(/Section 3: Submitted Facility & Live Meter Profile/);
    const sec4 = screen.getByText("Section 4: XGBoost Energy Consumption Forecast");
    const sec5 = screen.getByText("Section 5: NILM Appliance-Level Circuit Disaggregation");
    expect(sec1.compareDocumentPosition(sec2) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(sec2.compareDocumentPosition(sec3) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(sec3.compareDocumentPosition(sec4) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(sec4.compareDocumentPosition(sec5) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // Mode isolation: switching to CSV Dataset and back preserves Live state
    fireEvent.click(screen.getByRole("button", { name: "CSV Dataset" }));
    expect(screen.getByLabelText("Upload electricity CSV")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Live Smart Meter" }));
    expect(screen.getByText(/01 · Energy Forecasting Result/i)).toBeInTheDocument();
  });

  it("stops on Step 2 failure, preserves Step 1 output, and never starts Step 3", async () => {
    const calls: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/virtual-meter/health")) {
          return new Response(
            JSON.stringify({
              status: "connected",
              source: "virtual_smart_meter",
              stored_readings: 14,
              min_window_readings: 10,
              latest_timestamp: "2026-12-18T00:02:00Z",
              websocket_supported: true,
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/forecasting")) {
          calls.push("forecasting");
          return new Response(JSON.stringify(SAMPLE_STEP1), { status: 200 });
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/nilm")) {
          calls.push("nilm");
          return new Response(JSON.stringify({ detail: "NILM model weights unavailable." }), { status: 500 });
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/anomaly")) {
          calls.push("anomaly");
          return new Response(JSON.stringify(SAMPLE_STEP3), { status: 200 });
        }
        return new Response(JSON.stringify({ accepted: true }), { status: 200 });
      }),
    );

    renderLiveEnergyIntelligence();
    fireEvent.click(screen.getByRole("button", { name: "Live Smart Meter" }));

    const runBtn = await screen.findByRole("button", { name: /RUN AI ANALYSIS/i });
    await waitFor(() => expect(runBtn).toBeEnabled());
    fireEvent.click(runBtn);

    expect(await screen.findByRole("alert")).toHaveTextContent(/NILM model weights unavailable/i);
    expect(calls).toEqual(["forecasting", "nilm"]);
    expect(screen.getByText(/01 · Energy Forecasting Result/i)).toBeInTheDocument();
    expect(screen.queryByText(/03 · Anomaly Detection Result/i)).not.toBeInTheDocument();
  });

  it("supports cancelling an active client run cleanly without pretending backend work was aborted", async () => {
    let aborted = false;

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/v1/virtual-meter/health")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                status: "connected",
                source: "virtual_smart_meter",
                stored_readings: 12,
                min_window_readings: 10,
                latest_timestamp: "2026-12-18T00:02:00Z",
                websocket_supported: true,
              }),
              { status: 200 },
            ),
          );
        }
        if (url.endsWith("/api/v1/virtual-meter/analyze/forecasting")) {
          return new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => {
              aborted = true;
              reject(new DOMException("Aborted", "AbortError"));
            });
          });
        }
        return Promise.resolve(new Response(JSON.stringify({ accepted: true }), { status: 200 }));
      }),
    );

    renderLiveEnergyIntelligence();
    fireEvent.click(screen.getByRole("button", { name: "Live Smart Meter" }));

    const runBtn = await screen.findByRole("button", { name: /RUN AI ANALYSIS/i });
    await waitFor(() => expect(runBtn).toBeEnabled());
    fireEvent.click(runBtn);

    const cancelBtn = await screen.findByRole("button", { name: /Cancel Run/i });
    fireEvent.click(cancelBtn);

    expect(aborted).toBe(true);
    expect(
      await screen.findByText(/Stopped waiting for client response; any in-flight backend step may complete on the server/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /RUN AI ANALYSIS/i })).toBeEnabled();
  });
});
