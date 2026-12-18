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

import type {
  EnergyRecommendationResult,
  EnergySummaryResult,
} from "../types/energyAnalysis";

export const MIN_LIVE_WINDOW_READINGS = 10;
export const AUTO_CADENCE_SECONDS = 15;
export const STEP_TIMEOUT_MS = 25000;

export interface LivePipelineResults {
  forecasting: VirtualMeterAiAnalysis["forecasting"] | null;
  nilm: VirtualMeterAiAnalysis["nilm"] | null;
  anomaly_detection: VirtualMeterAiAnalysis["anomaly_detection"] | null;
  recommendation_result: EnergyRecommendationResult | null;
  summary: EnergySummaryResult | null;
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
    recommendation_result: null,
    summary: null,
    analyzed_at_utc: null,
    readings_count: null,
  };
}

function buildFallbackRecommendationAndSummary(
  fc: VirtualMeterAiAnalysis["forecasting"],
  nilm: VirtualMeterAiAnalysis["nilm"],
  anom: VirtualMeterAiAnalysis["anomaly_detection"],
  appliances: ApplianceState[],
  readingsCount: number,
  tariffInrPerKwh: number,
  monthlyBudgetInr: number,
  occupants: number,
  areaSqft: number,
): { recommendation_result: EnergyRecommendationResult; summary: EnergySummaryResult } {
  const exp24h = fc.next_24h_total_kwh ?? fc.predicted_24h_total_kwh;
  const expMonthlyKwh = fc.expected_monthly_kwh ?? Number((exp24h * 30).toFixed(2));
  const expMonthlyBill = fc.expected_monthly_bill_inr ?? Number((expMonthlyKwh * tariffInrPerKwh).toFixed(2));
  const overBudget = monthlyBudgetInr > 0 && expMonthlyBill > monthlyBudgetInr;
  const budgetStatus = overBudget ? "over_budget" : monthlyBudgetInr > 0 ? "within_budget" : "no_budget_set";
  const budgetVariance = monthlyBudgetInr > 0 ? Number((expMonthlyBill - monthlyBudgetInr).toFixed(2)) : 0;

  const activeSorted = appliances
    .filter((a) => a.status === "ON" && a.currentPowerW > 0)
    .sort((a, b) => b.currentPowerW - a.currentPowerW);
  const topApp = activeSorted[0];
  const liveTotalW = Math.max(
    fc.current_power_kw * 1000,
    activeSorted.reduce((acc, a) => acc + a.currentPowerW, 0),
    1,
  );
  const topComp = [...nilm.comparison].sort((a, b) => b.simulator_actual_power_w - a.simulator_actual_power_w)[0];
  const highestSegment = topApp
    ? `${topApp.name} (${Math.round(topApp.currentPowerW)} W · ${((topApp.currentPowerW / liveTotalW) * 100).toFixed(1)}%)`
    : topComp && topComp.simulator_actual_power_w > 0
      ? `${topComp.display_name} (${Math.round(topComp.simulator_actual_power_w)} W ref)`
      : `Peak forecasted rate ${fc.predicted_next_hour_kwh.toFixed(2)} kWh/h`;

  const recommendations: EnergyRecommendationResult["recommendations"] = [];
  const warnings: EnergyRecommendationResult["high_consumption_warnings"] = [];

  for (const app of activeSorted) {
    const sharePct = (app.currentPowerW / liveTotalW) * 100;
    if (sharePct >= 25) {
      warnings.push({
        appliance_type_code: app.appliance_id,
        display_name: app.name,
        share_pct: Number(sharePct.toFixed(1)),
        estimated_energy_kwh: Number((app.currentPowerW / 1000).toFixed(4)),
        peak_power_w: Math.round(app.currentPowerW),
        severity: sharePct >= 35 ? "High" : "Medium",
        message: `${app.name} draws ${Math.round(app.currentPowerW)} W (${sharePct.toFixed(1)}% of active live load).`,
      });
    }
    if (app.currentPowerW >= 300) {
      const savKwh = Number(Math.min((app.currentPowerW / 1000) * 30, expMonthlyKwh * 0.25).toFixed(2));
      const savInr = Number((savKwh * tariffInrPerKwh).toFixed(2));
      const redPct = expMonthlyKwh > 0 ? Number(((savKwh / expMonthlyKwh) * 100).toFixed(2)) : 0;
      recommendations.push({
        title: `Optimize ${app.name} Duty Cycle`,
        source: "live_smart_meter_telemetry",
        priority: overBudget || sharePct >= 35 ? "High" : "Medium",
        reason: `${app.name} draws ${Math.round(app.currentPowerW)} W (${sharePct.toFixed(1)}% of current load). Trimming 1h/day reduces monthly projection.`,
        suggested_change: `Reduce ${app.name} daily runtime by 1 hour or avoid concurrent heavy loads.`,
        recommended_schedule: "Stagger high-wattage operation outside evening peak hours.",
        estimated_monthly_saving_kwh: savKwh,
        estimated_monthly_saving_inr: savInr,
        consumption_reduction_pct: redPct,
      });
    }
  }

  if (anom.anomaly_detected) {
    recommendations.push({
      title: "Investigate Live Load Spike Anomaly",
      source: "anomaly_detection_model",
      priority: "High",
      reason: anom.possible_cause,
      suggested_change: "Check active high-draw appliances against expected rated wattage.",
      recommended_schedule: "Immediate check while spike remains active.",
      estimated_monthly_saving_kwh: 0,
      estimated_monthly_saving_inr: 0,
      consumption_reduction_pct: 0,
    });
  }

  const totalSavKwh = Number(
    Math.min(
      recommendations.reduce((s, r) => s + r.estimated_monthly_saving_kwh, 0),
      expMonthlyKwh * 0.6,
    ).toFixed(2),
  );
  const totalSavInr = Number((totalSavKwh * tariffInrPerKwh).toFixed(2));
  const totalRedPct = expMonthlyKwh > 0 ? Number(((totalSavKwh / expMonthlyKwh) * 100).toFixed(2)) : 0;

  return {
    recommendation_result: {
      recommendations,
      high_consumption_warnings: warnings,
      potential_monthly_saving_kwh: totalSavKwh,
      potential_monthly_saving_inr: totalSavInr,
      potential_reduction_pct: totalRedPct,
      budget_status: budgetStatus,
      budget_variance_inr: budgetVariance,
      per_occupant_daily_kwh: Number((exp24h / Math.max(1, occupants)).toFixed(2)),
      per_sqft_monthly_kwh: Number((expMonthlyKwh / Math.max(1, areaSqft)).toFixed(3)),
      highest_consuming_segment: highestSegment,
      disclaimer:
        "Savings figures are hypothetical estimates derived from live Virtual Smart Meter readings, forecasting output, and your flat tariff — not measured utility guarantees.",
    },
    summary: {
      total_historical_kwh: nilm.aggregate_energy_kwh,
      analysis_span_days: 0.01,
      next_24h_forecast_kwh: exp24h,
      next_7d_forecast_kwh: fc.next_7d_total_kwh ?? null,
      highest_consuming_segment: highestSegment,
      estimated_monthly_bill_inr: expMonthlyBill,
      monthly_budget_inr: monthlyBudgetInr,
      budget_status: budgetStatus,
      budget_variance_inr: budgetVariance,
      potential_monthly_saving_kwh: totalSavKwh,
      potential_monthly_saving_inr: totalSavInr,
      potential_reduction_pct: totalRedPct,
      efficiency_insights: [
        `Live aggregate draw is ${fc.current_power_kw.toFixed(2)} kW across ${readingsCount} buffered readings.`,
        `Forecasted daily load is ${exp24h.toFixed(2)} kWh (${(exp24h / Math.max(1, occupants)).toFixed(2)} kWh/occupant/day); trend is ${fc.trend}.`,
        overBudget
          ? `Estimated monthly bill (₹${expMonthlyBill.toLocaleString("en-IN")}) exceeds your ₹${monthlyBudgetInr.toLocaleString("en-IN")} budget.`
          : `Estimated monthly bill at ₹${tariffInrPerKwh.toFixed(2)}/kWh is ₹${expMonthlyBill.toLocaleString("en-IN")}.`,
      ],
    },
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
  const [tariffInrPerKwh, setTariffInrPerKwh] = useState<number>(8.0);
  const [monthlyBudgetInr, setMonthlyBudgetInr] = useState<number>(4500);
  const [occupants, setOccupants] = useState<number>(4);
  const [areaSqft, setAreaSqft] = useState<number>(1400);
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
    tariffInrPerKwh,
    monthlyBudgetInr,
    occupants,
    areaSqft,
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
      tariffInrPerKwh,
      monthlyBudgetInr,
      occupants,
      areaSqft,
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
    tariffInrPerKwh,
    monthlyBudgetInr,
    occupants,
    areaSqft,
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
    const id = window.setInterval(() => {
      if (!ac.signal.aborted) {
        void refreshHealth(ac.signal);
      }
    }, 2000);
    return () => {
      window.clearInterval(id);
      ac.abort();
    };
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
          tariff_inr_per_kwh: streamSnapshotRef.current.tariffInrPerKwh,
          monthly_budget_inr: streamSnapshotRef.current.monthlyBudgetInr,
          occupants: streamSnapshotRef.current.occupants,
          area_sqft: streamSnapshotRef.current.areaSqft,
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

      // Step 2: NILM Appliance Disaggregation (pass same fresh readingsBatch snapshot!)
      activeStep = "nilm";
      const s2 = await executeStep("nilm", base, readingsBatch);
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

      // Step 3: Anomaly Detection + Live Recommendations & Final Summary
      activeStep = "anomaly";
      const s3 = await executeStep("anomaly", base, readingsBatch);
      if (!mountedRef.current || runIdRef.current !== runId) return;

      const latestSnap = streamSnapshotRef.current;
      const derived = buildFallbackRecommendationAndSummary(
        s1.result,
        s2.result,
        s3.result,
        latestSnap.appliances,
        s3.readings_count,
        latestSnap.tariffInrPerKwh,
        latestSnap.monthlyBudgetInr,
        latestSnap.occupants,
        latestSnap.areaSqft,
      );
      const recResult = s3.result.recommendation_result ?? derived.recommendation_result;
      const summaryResult = s3.result.summary ?? derived.summary;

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
        recommendation_result: recResult,
        summary: summaryResult,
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
        recommendation_result: recResult,
        summary: summaryResult,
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

  // Fixed-cadence automatic runner (triggers right away when toggled on, then repeats on cadence)
  useEffect(() => {
    if (!active || !autoCadenceEnabled) return;
    const maybeRun = () => {
      const snap = streamSnapshotRef.current;
      const bufferedCount = Math.max(snap.ticks.length, snap.serverStoredReadings);
      if (!inFlightRef.current && bufferedCount >= snap.minWindowReadings) {
        void runPipeline();
      }
    };
    maybeRun();
    const interval = window.setInterval(maybeRun, AUTO_CADENCE_SECONDS * 1000);
    return () => window.clearInterval(interval);
  }, [active, autoCadenceEnabled, runPipeline]);

  return {
    buildingCategory,
    setBuildingCategory,
    tariffInrPerKwh,
    setTariffInrPerKwh,
    monthlyBudgetInr,
    setMonthlyBudgetInr,
    occupants,
    setOccupants,
    areaSqft,
    setAreaSqft,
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
