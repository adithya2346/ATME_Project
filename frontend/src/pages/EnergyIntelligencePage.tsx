import React, { useCallback, useEffect, useRef, useState } from "react";
import { AnalysisInputForm } from "../components/energy-intelligence/AnalysisInputForm";
import { ForecastResultSection } from "../components/energy-intelligence/ForecastResultSection";
import { LiveSmartMeterPanel, type LiveSequentialSteps } from "../components/energy-intelligence/LiveSmartMeterPanel";
import { NilmResultSection } from "../components/energy-intelligence/NilmResultSection";
import {
  FinalEnergySummarySection,
  RecommendationsResultSection,
  SubmittedUserProfileSection,
} from "../components/energy-intelligence/SummaryAndRecommendationsSection";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { useOptionalVirtualMeter } from "../context/VirtualMeterContext";
import { API_BASE_URL, ApiError, api } from "../lib/api";
import type { VirtualMeterAiAnalysis } from "../types/virtualMeter";
import { inspectCsvFile } from "../lib/csvPreview";
import type {
  CsvClientPreview,
  EnergyAnalysisJobResponse,
  EnergyUserDetailsForm,
} from "../types/energyAnalysis";

export default function EnergyIntelligencePage({
  token,
  defaultFullName = "",
  defaultEmail = "",
  initialJobId = null,
  onJobIdChange,
}: {
  token: string;
  defaultFullName?: string;
  defaultEmail?: string;
  initialJobId?: string | null;
  onJobIdChange?: (jobId: string | null) => void;
}) {
  const { location } = useLocationWeather();
  const virtualMeter = useOptionalVirtualMeter();
  const [dataSource, setDataSource] = useState<"csv" | "live_smart_meter">("csv");
  const [liveRunning, setLiveRunning] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveResult, setLiveResult] = useState<VirtualMeterAiAnalysis | null>(null);
  const [liveSteps, setLiveSteps] = useState<LiveSequentialSteps>({
    forecasting: { status: "waiting", error: null },
    nilm: { status: "waiting", error: null },
    anomaly: { status: "waiting", error: null },
  });

  const [form, setForm] = useState<EnergyUserDetailsForm>({
    fullName: defaultFullName,
    email: defaultEmail,
    buildingType: "House",
    occupants: 4,
    areaSqft: 1400,
    location: location.placeLabel || "Bengaluru, Karnataka, IN",
    tariffInrPerKwh: 8.0,
    monthlyBudgetInr: 4500,
  });

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [csvPreview, setCsvPreview] = useState<CsvClientPreview | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [sampleLoading, setSampleLoading] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [running, setRunning] = useState(false);
  const [pipelineError, setPipelineError] = useState<string | null>(null);
  const [jobState, setJobState] = useState<EnergyAnalysisJobResponse | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const pollAbortRef = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    pollAbortRef.current?.abort();
    pollAbortRef.current = null;
  }, []);

  const pollJob = useCallback(
    async (jobId: string) => {
      if (!mountedRef.current) return;
      pollAbortRef.current?.abort();
      const ac = new AbortController();
      pollAbortRef.current = ac;
      try {
        const snap = await api.getEnergyAnalysisJob(token, jobId, ac.signal);
        if (!mountedRef.current || ac.signal.aborted) return;
        setJobState(snap);
        if (snap.status === "processing") {
          pollTimerRef.current = window.setTimeout(() => void pollJob(jobId), 250);
        } else {
          setRunning(false);
          if (snap.status === "failed" && snap.error) {
            setPipelineError(snap.error);
          }
        }
      } catch (err) {
        if ((err as Error).name === "AbortError" || !mountedRef.current) return;
        setRunning(false);
        setPipelineError((err as Error).message || "Lost connection while polling AI pipeline progress.");
      }
    },
    [token]
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, [stopPolling]);

  // Restore server-backed job state on deep-link / refresh without saving CSV contents in browser storage
  useEffect(() => {
    if (!initialJobId || !token) return;
    if (jobState?.job_id === initialJobId) return;
    setRunning(true);
    setPipelineError(null);
    void pollJob(initialJobId);
  }, [initialJobId, token, pollJob, jobState?.job_id]);

  const handleFileChosen = async (file: File | null) => {
    setFormError(null);
    setPipelineError(null);
    if (!file) return;
    setSelectedFile(file);
    const preview = await inspectCsvFile(file);
    if (mountedRef.current) {
      setCsvPreview(preview);
    }
  };

  const handleLoadSample = async (kind: "hourly" | "residential_1min") => {
    setSampleLoading(kind);
    setFormError(null);
    try {
      const f = await api.fetchEnergySampleCsv(token, kind);
      if (kind === "residential_1min") {
        setForm((prev) => ({ ...prev, buildingType: "House" }));
      }
      await handleFileChosen(f);
    } catch (err) {
      setFormError((err as Error).message || "Unable to load sample CSV.");
    } finally {
      if (mountedRef.current) setSampleLoading(null);
    }
  };

  const validateBeforeRun = (): string | null => {
    if (form.fullName.trim().length < 2) return "Enter your Full Name (at least 2 characters).";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) return "Enter a valid Email Address.";
    if (!Number.isFinite(form.occupants) || form.occupants < 1) return "Number of Occupants must be at least 1.";
    if (!Number.isFinite(form.areaSqft) || form.areaSqft <= 0) return "Building Area must be greater than 0 sq ft.";
    if (form.location.trim().length < 2) return "Enter a building Location.";
    if (!Number.isFinite(form.tariffInrPerKwh) || form.tariffInrPerKwh < 0) return "Electricity Tariff must be 0 or positive.";
    if (!Number.isFinite(form.monthlyBudgetInr) || form.monthlyBudgetInr < 0) return "Monthly Budget must be 0 or positive.";
    if (!selectedFile || !csvPreview) return "Upload an electricity consumption CSV file before analyzing.";
    if (!csvPreview.valid) return csvPreview.error || "Fix CSV validation errors before starting analysis.";
    return null;
  };

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    stopPolling();
    const errMsg = validateBeforeRun();
    if (errMsg || !selectedFile) {
      setFormError(errMsg || "Select a valid CSV file.");
      return;
    }
    setFormError(null);
    setPipelineError(null);
    setRunning(true);

    try {
      const initial = await api.analyzeEnergy(token, form, selectedFile, true);
      if (!mountedRef.current) return;
      setJobState(initial);
      if (initial.job_id) {
        onJobIdChange?.(initial.job_id);
      }
      if (initial.status === "processing" && initial.job_id) {
        pollTimerRef.current = window.setTimeout(() => void pollJob(initial.job_id!), 200);
      } else {
        setRunning(false);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setRunning(false);
      setPipelineError(err instanceof ApiError ? err.message : (err as Error).message || "Failed to start analysis.");
    }
  };

  const steps = jobState?.steps ?? {
    forecasting: { status: "waiting" as const, error: null },
    nilm: { status: "waiting" as const, error: null },
    recommendations: { status: "waiting" as const, error: null },
  };

  const handleRunLiveAnalysis = async () => {
    setLiveRunning(true);
    setLiveError(null);
    setLiveResult(null);
    setLiveSteps({
      forecasting: { status: "running", error: null },
      nilm: { status: "waiting", error: null },
      anomaly: { status: "waiting", error: null },
    });

    const base = (virtualMeter?.backendUrl || API_BASE_URL).replace(/\/+$/, "");
    const snapshot = {
      action: "reading" as const,
      timestamp: new Date().toISOString(),
      meter_id: "VIRTUAL_METER_001",
      source: "virtual_smart_meter" as const,
      voltage: virtualMeter?.voltage ?? 230,
      current: virtualMeter?.current ?? 0,
      frequency: virtualMeter?.frequency ?? 50,
      total_power_w: virtualMeter?.totalPowerW ?? 0,
      energy_kwh: virtualMeter?.totalEnergyKwh ?? 0,
      maximum_capacity_w: virtualMeter?.maxCapacityW ?? 4000,
      overload: virtualMeter?.isOverload ?? false,
      appliances: (virtualMeter?.appliances ?? []).map((a) => ({
        appliance_id: a.appliance_id,
        name: a.name,
        status: a.status,
        power_w: a.status === "ON" ? a.currentPowerW : 0,
      })),
    };

    try {
      // Step 1: Ingest latest reading so backend has live context, then execute backend AI pipeline
      const ingestRes = await fetch(`${base}/api/v1/virtual-meter/readings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(snapshot),
      });
      if (!ingestRes.ok) {
        throw new Error(`Reading ingestion failed (HTTP ${ingestRes.status})`);
      }

      const analyzeRes = await fetch(`${base}/api/v1/virtual-meter/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ building_category: "Residential" }),
      });
      if (!analyzeRes.ok) {
        const txt = await analyzeRes.text();
        throw new Error(txt || `Backend AI analysis failed (HTTP ${analyzeRes.status})`);
      }
      const data = (await analyzeRes.json()) as VirtualMeterAiAnalysis;
      if (!mountedRef.current) return;

      // Advance step states strictly from real backend response sections
      setLiveSteps({
        forecasting: { status: data.forecasting ? "completed" : "failed", error: data.forecasting ? null : "Missing forecast output" },
        nilm: { status: data.nilm ? "completed" : "failed", error: data.nilm ? null : "Missing NILM output" },
        anomaly: { status: data.anomaly_detection ? "completed" : "failed", error: data.anomaly_detection ? null : "Missing anomaly output" },
      });
      virtualMeter?.notifications?.reportAnalysis(data);
      setLiveResult(data);
    } catch (err) {
      if (!mountedRef.current) return;
      const msg = (err as Error).message || "Sequential AI execution failed.";
      setLiveError(msg);
      setLiveSteps((prev) => ({
        forecasting: prev.forecasting.status === "running" ? { status: "failed", error: msg } : prev.forecasting,
        nilm: prev.nilm.status === "running" ? { status: "failed", error: msg } : prev.nilm,
        anomaly: prev.anomaly.status === "running" ? { status: "failed", error: msg } : prev.anomaly,
      }));
    } finally {
      if (mountedRef.current) setLiveRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Data Source Selection: CSV Dataset vs Live Smart Meter */}
      <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-foreground">Data Source Selection</p>
          <p className="text-xs text-muted-foreground">Choose between uploaded CSV datasets or the live Virtual Smart Meter stream.</p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setDataSource("csv")}
            className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
              dataSource === "csv" ? "bg-glow text-black font-semibold" : "glass-pill text-muted-foreground hover:text-foreground"
            }`}
          >
            CSV Dataset
          </button>
          <button
            type="button"
            onClick={() => setDataSource("live_smart_meter")}
            className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
              dataSource === "live_smart_meter" ? "bg-glow text-black font-semibold" : "glass-pill text-muted-foreground hover:text-foreground"
            }`}
          >
            Live Smart Meter
          </button>
        </div>
      </div>

      {dataSource === "live_smart_meter" ? (
        <LiveSmartMeterPanel
          steps={liveSteps}
          running={liveRunning}
          error={liveError}
          result={liveResult}
          onRunAnalysis={() => void handleRunLiveAnalysis()}
        />
      ) : (
        <>
          {csvPreview?.valid && (
            <div role="status" className="rounded-2xl border border-glow/40 bg-glow/10 px-4 py-2.5 text-xs text-glow">
              Dataset ready for AI analysis.
            </div>
          )}
          <AnalysisInputForm
            form={form}
            setForm={setForm}
            activePlaceLabel={location.placeLabel}
            csvPreview={csvPreview}
            dragActive={dragActive}
            setDragActive={setDragActive}
            sampleLoading={sampleLoading}
            formError={formError}
            running={running}
            pipelineError={pipelineError}
            steps={steps}
            fileInputRef={fileInputRef}
            onFileChosen={handleFileChosen}
            onLoadSample={handleLoadSample}
            onSubmit={handleAnalyze}
            onStopPolling={() => {
              stopPolling();
              setRunning(false);
              setPipelineError("Stopped client polling view; backend processing may still finish on the server.");
            }}
          />
          {jobState && <SubmittedUserProfileSection jobState={jobState} />}
          {jobState?.forecast_result && <ForecastResultSection fc={jobState.forecast_result} />}
          {jobState?.nilm_result && <NilmResultSection nilm={jobState.nilm_result} />}
          {jobState?.recommendation_result && <RecommendationsResultSection rec={jobState.recommendation_result} />}
          {jobState?.summary && <FinalEnergySummarySection summary={jobState.summary} />}
        </>
      )}
    </div>
  );
}
