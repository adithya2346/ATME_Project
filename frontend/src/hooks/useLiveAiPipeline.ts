import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL } from "../lib/api";
import type {
  ApplianceState,
  LiveHealthResponse,
  LiveSequentialSteps,
  LiveStepApiResponse,
  LiveStepKey,
  MeterTickPoint,
  VirtualMeterAiAnalysis,
  VirtualMeterReadingPayload,
} from "../types/virtualMeter";

export const MIN_LIVE_WINDOW_READINGS = 10;
export const AUTO_CADENCE_SECONDS = 60;
export const STEP_TIMEOUT_MS = 25000;

export interface LivePipelineResults {
  forecasting: VirtualMeterAiAnalysis["forecasting"] | null;
  nilm: VirtualMeterAiAnalysis["nilm"] | null;
  anomaly_detection: VirtualMeterAiAnalysis["anomaly_detection"] | null;
  analyzed_at_utc: string | null;
  readings_count: number | null;
}

export function createInitialLiveSteps(): LiveSequentialSteps {
  return {
    forecasting: {
      status: "waiting",
      lastUpdatedUtc: null,
      readingsCount: null,
      windowStartUtc: null,
      windowEndUtc: null,
      error: null,
    },
    nilm: {
      status: "waiting",
      lastUpdatedUtc: null,
      readingsCount: null,
      windowStartUtc: null,
      windowEndUtc: null,
      error: null,
    },
    anomaly: {
      status: "waiting",
      lastUpdatedUtc: null,
      readingsCount: null,
      windowStartUtc: null,
      windowEndUtc: null,
      error: null,
    },
  };
}

function createEmptyResults(): LivePipelineResults {
  return {
    forecasting: null,
    nilm: null,
    anomaly_detection: null,
    analyzed_at_utc: null,
    readings_count: null,
  };
}

async function extractErrorDetail(res: Response, step: LiveStepKey): Promise<string> {
  const fallback = `Step '${step}' failed (HTTP ${res.status}).`;
  try {
    const raw = await res.text();
    if (!raw) return fallback;
    try {
      const parsed = JSON.parse(raw) as { detail?: unknown; message?: unknown };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail;
      if (typeof parsed.message === "string" && parsed.message.trim()) return parsed.message;
    } catch {
      return raw.trim();
    }
    return fallback;
  } catch {
    return fallback;
  }
}

export function useLiveAiPipeline({
  active,
  backendUrl = API_BASE_URL,
  meterId = "VIRTUAL_METER_001",
  ticks,
  voltage,
  maxCapacityW,
  frequency,
  appliances,
  onCompleteAnalysis,
}: {
  active: boolean;
  backendUrl?: string;
  meterId?: string;
  ticks: MeterTickPoint[];
  voltage: number;
  maxCapacityW: number;
  frequency: number;
  appliances: ApplianceState[];
  onCompleteAnalysis?: (analysis: VirtualMeterAiAnalysis) => void;
}) {
  const [buildingCategory, setBuildingCategory] = useState<"Residential" | "Commercial" | "Office" | "Industrial">("Residential");
  const [autoCadenceEnabled, setAutoCadenceEnabled] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [steps, setSteps] = useState<LiveSequentialSteps>(createInitialLiveSteps);
  const [results, setResults] = useState<LivePipelineResults>(createEmptyResults);
  const [serverStoredReadings, setServerStoredReadings] = useState<number>(0);
  const [minWindowReadings, setMinWindowReadings] = useState<number>(MIN_LIVE_WINDOW_READINGS);

  const mountedRef = useRef(true);
  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef(0);
  const onCompleteRef = useRef(onCompleteAnalysis);

  // Keep latest stream inputs in refs cleanly via effect so sequential runs never race or read stale closures
  const streamSnapshotRef = useRef({
    ticks,
    voltage,
    maxCapacityW,
    frequency,
    appliances,
    meterId,
    buildingCategory,
    serverStoredReadings,
    minWindowReadings,
  });

  useEffect(() => {
    onCompleteRef.current = onCompleteAnalysis;
  }, [onCompleteAnalysis]);

  useEffect(() => {
    streamSnapshotRef.current = {
      ticks,
      voltage,
      maxCapacityW,
      frequency,
      appliances,
      meterId,
      buildingCategory,
      serverStoredReadings,
      minWindowReadings,
    };
  }, [
    ticks,
    voltage,
    maxCapacityW,
    frequency,
    appliances,
    meterId,
    buildingCategory,
    serverStoredReadings,
    minWindowReadings,
  ]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      runIdRef.current += 1;
      abortRef.current?.abort();
      abortRef.current = null;
      inFlightRef.current = false;
    };
  }, []);

  const refreshHealth = useCallback(async (signal?: AbortSignal) => {
    const base = backendUrl.replace(/\/+$/, "");
    try {
      const res = await fetch(`${base}/api/v1/virtual-meter/health`, { signal });
      if (!res.ok) return;
      const data = (await res.json()) as LiveHealthResponse;
      if (!mountedRef.current || signal?.aborted) return;
      if (typeof data.stored_readings === "number") {
        setServerStoredReadings(data.stored_readings);
      }
      if (typeof data.min_window_readings === "number" && data.min_window_readings > 0) {
        setMinWindowReadings(data.min_window_readings);
      }
    } catch {
      // Ignore silent probe failure when panel switches away or backend is offline
    }
  }, [backendUrl]);

  useEffect(() => {
    if (!active) return;
    const ac = new AbortController();
    void refreshHealth(ac.signal);
    return () => ac.abort();
  }, [active, refreshHealth]);

  const effectiveWindowCount = Math.max(ticks.length, serverStoredReadings);
  const windowReady = effectiveWindowCount >= minWindowReadings;

  const cancelPipeline = useCallback(() => {
    if (!inFlightRef.current) return;
    runIdRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    inFlightRef.current = false;
    setRunning(false);
    setSteps((prev) => ({
      forecasting: prev.forecasting.status === "running" ? { ...prev.forecasting, status: "waiting" } : prev.forecasting,
      nilm: prev.nilm.status === "running" ? { ...prev.nilm, status: "waiting" } : prev.nilm,
      anomaly: prev.anomaly.status === "running" ? { ...prev.anomaly, status: "waiting" } : prev.anomaly,
    }));
    setNotice("Stopped waiting for client response; any in-flight backend step may complete on the server.");
  }, []);

  const buildUploadBatch = (): VirtualMeterReadingPayload[] | undefined => {
    const snap = streamSnapshotRef.current;
    if (!snap.ticks.length) return undefined;
    const windowSlice = snap.ticks.slice(-60);
    return windowSlice.map((tick, idx) => {
      const isLast = idx === windowSlice.length - 1;
      const v = tick.voltage > 0 ? tick.voltage : snap.voltage || 230;
      return {
        action: "reading" as const,
        timestamp: tick.timestamp,
        meter_id: snap.meterId,
        source: "virtual_smart_meter" as const,
        voltage: Number(v.toFixed(2)),
        current: Number((tick.current ?? tick.totalPowerW / Math.max(v, 1)).toFixed(2)),
        frequency: Number((tick.frequency || snap.frequency || 50).toFixed(2)),
        total_power_w: tick.totalPowerW,
        energy_kwh: Number(Math.max(0, tick.energyKwhCumulative).toFixed(6)),
        maximum_capacity_w: snap.maxCapacityW || 4000,
        overload: Boolean(tick.overload),
        appliances: isLast
          ? snap.appliances.map((a) => ({
              appliance_id: a.appliance_id,
              name: a.name,
              status: a.status,
              power_w: Math.round(a.status === "ON" ? a.currentPowerW : 0),
            }))
          : [],
      };
    });
  };

  const executeStep = async <K extends LiveStepKey>(
    step: K,
    base: string,
    payloadReadings?: VirtualMeterReadingPayload[],
  ): Promise<LiveStepApiResponse<K>> => {
    const ac = new AbortController();
    abortRef.current = ac;
    let timedOut = false;
    const timeoutId = window.setTimeout(() => {
      timedOut = true;
      ac.abort();
    }, STEP_TIMEOUT_MS);

    try {
      const res = await fetch(`${base}/api/v1/virtual-meter/analyze/${step}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ac.signal,
        body: JSON.stringify({
          ...(payloadReadings ? { readings: payloadReadings } : {}),
          building_category: streamSnapshotRef.current.buildingCategory,
        }),
      });
      if (!res.ok) {
        throw new Error(await extractErrorDetail(res, step));
      }
      return (await res.json()) as LiveStepApiResponse<K>;
    } catch (err) {
      if (timedOut) {
        throw new Error(`Step '${step}' timed out after ${STEP_TIMEOUT_MS / 1000}s.`);
      }
      throw err;
    } finally {
      window.clearTimeout(timeoutId);
      if (abortRef.current === ac) {
        abortRef.current = null;
      }
    }
  };

  const runPipeline = useCallback(async () => {
    // Concurrency guard: only one live pipeline execution at a time
    if (inFlightRef.current) return;

    const snap = streamSnapshotRef.current;
    const bufferedCount = Math.max(snap.ticks.length, snap.serverStoredReadings);
    if (bufferedCount < snap.minWindowReadings) {
      setError(
        `Minimum window of ${snap.minWindowReadings} live readings required (${bufferedCount} / ${snap.minWindowReadings} buffered). Start the meter stream first.`,
      );
      return;
    }

    const runId = ++runIdRef.current;
    inFlightRef.current = true;
    setRunning(true);
    setError(null);
    setNotice(null);

    const base = backendUrl.replace(/\/+$/, "");
    let activeStep: LiveStepKey = "forecasting";

    // Reset all step states before executing strictly sequentially: 1 -> 2 -> 3
    setSteps(createInitialLiveSteps());
    setResults(createEmptyResults());

    try {
      // Step 1: Forecasting (delivers buffered ticks if any so store holds latest window)
      setSteps((prev) => ({
        ...prev,
        forecasting: { ...prev.forecasting, status: "running", error: null },
      }));
      const readingsBatch = buildUploadBatch();
      const s1 = await executeStep("forecasting", base, readingsBatch);
      if (!mountedRef.current || runIdRef.current !== runId) return;

      setServerStoredReadings((prev) => Math.max(prev, s1.readings_count));
      setSteps((prev) => ({
        ...prev,
        forecasting: {
          status: "completed",
          lastUpdatedUtc: s1.completed_at_utc,
          readingsCount: s1.readings_count,
          windowStartUtc: s1.window_start_utc,
          windowEndUtc: s1.window_end_utc,
          error: null,
        },
        nilm: { ...prev.nilm, status: "running", error: null },
      }));
      setResults((prev) => ({
        ...prev,
        forecasting: s1.result,
        readings_count: s1.readings_count,
      }));

      // Step 2: NILM Appliance Disaggregation
      activeStep = "nilm";
      const s2 = await executeStep("nilm", base);
      if (!mountedRef.current || runIdRef.current !== runId) return;

      setSteps((prev) => ({
        ...prev,
        nilm: {
          status: "completed",
          lastUpdatedUtc: s2.completed_at_utc,
          readingsCount: s2.readings_count,
          windowStartUtc: s2.window_start_utc,
          windowEndUtc: s2.window_end_utc,
          error: null,
        },
        anomaly: { ...prev.anomaly, status: "running", error: null },
      }));
      setResults((prev) => ({
        ...prev,
        nilm: s2.result,
        readings_count: s2.readings_count,
      }));

      // Step 3: Anomaly Detection
      activeStep = "anomaly";
      const s3 = await executeStep("anomaly", base);
      if (!mountedRef.current || runIdRef.current !== runId) return;

      setSteps((prev) => ({
        ...prev,
        anomaly: {
          status: "completed",
          lastUpdatedUtc: s3.completed_at_utc,
          readingsCount: s3.readings_count,
          windowStartUtc: s3.window_start_utc,
          windowEndUtc: s3.window_end_utc,
          error: null,
        },
      }));
      setResults({
        forecasting: s1.result,
        nilm: s2.result,
        anomaly_detection: s3.result,
        analyzed_at_utc: s3.completed_at_utc,
        readings_count: s3.readings_count,
      });

      onCompleteRef.current?.({
        analyzed_at_utc: s3.completed_at_utc,
        source: s3.source,
        readings_count: s3.readings_count,
        forecasting: s1.result,
        nilm: s2.result,
        anomaly_detection: s3.result,
      });
    } catch (err) {
      if (!mountedRef.current || runIdRef.current !== runId) return;
      const msg = (err as Error).message || `Sequential '${activeStep}' step failed.`;
      setError(msg);
      // Stop on failure, mark failing step Failed, leave downstream Waiting, preserve upstream outputs
      setSteps((prev) => ({
        ...prev,
        [activeStep]: {
          ...prev[activeStep],
          status: "failed",
          lastUpdatedUtc: new Date().toISOString(),
          error: msg,
        },
      }));
    } finally {
      if (runIdRef.current === runId) {
        inFlightRef.current = false;
        if (mountedRef.current) {
          setRunning(false);
        }
      }
    }
  }, [backendUrl]);

  // Fixed-cadence automatic runner (60s interval, never per-reading, respects window + concurrency guards)
  useEffect(() => {
    if (!active || !autoCadenceEnabled) return;
    const interval = window.setInterval(() => {
      const snap = streamSnapshotRef.current;
      const bufferedCount = Math.max(snap.ticks.length, snap.serverStoredReadings);
      if (!inFlightRef.current && bufferedCount >= snap.minWindowReadings) {
        void runPipeline();
      }
    }, AUTO_CADENCE_SECONDS * 1000);
    return () => window.clearInterval(interval);
  }, [active, autoCadenceEnabled, runPipeline]);

  return {
    buildingCategory,
    setBuildingCategory,
    autoCadenceEnabled,
    setAutoCadenceEnabled,
    running,
    error,
    notice,
    steps,
    results,
    serverStoredReadings,
    minWindowReadings,
    effectiveWindowCount,
    windowReady,
    runPipeline,
    cancelPipeline,
    refreshHealth,
  };
}
