import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { AnalysisInputForm } from "../components/energy-intelligence/AnalysisInputForm";
import { PageHeader } from "../components/ui/Primitives";
import {
  FinalEnergySummarySection,
  RecommendationsResultSection,
  SubmittedUserProfileSection,
} from "../components/energy-intelligence/SummaryAndRecommendationsSection";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { useOptionalVirtualMeter } from "../context/VirtualMeterContext";
import { useLiveAiPipeline } from "../hooks/useLiveAiPipeline";
import { API_BASE_URL, ApiError, api } from "../lib/api";
import { inspectCsvFile } from "../lib/csvPreview";
import type {
  CsvClientPreview,
  EnergyAnalysisJobResponse,
  EnergyUserDetailsForm,
} from "../types/energyAnalysis";

const ForecastResultSection = lazy(() =>
  import("../components/energy-intelligence/ForecastResultSection").then((m) => ({
    default: m.ForecastResultSection,
  }))
);
const NilmResultSection = lazy(() =>
  import("../components/energy-intelligence/NilmResultSection").then((m) => ({
    default: m.NilmResultSection,
  }))
);
const LiveSmartMeterPanel = lazy(() =>
  import("../components/energy-intelligence/LiveSmartMeterPanel").then((m) => ({
    default: m.LiveSmartMeterPanel,
  }))
);

const EMPTY_TICKS: NonNullable<ReturnType<typeof useOptionalVirtualMeter>>["ticks"] = [];
const EMPTY_APPLIANCES: NonNullable<ReturnType<typeof useOptionalVirtualMeter>>["appliances"] = [];

/**
 * Isolated 1-Hz meter subscriber so live simulator ticks never re-render the CSV pipeline.
 */
function LiveModeContainer({
  active,
  defaultFullName,
  defaultEmail,
  placeLabel,
}: {
  active: boolean;
  defaultFullName: string;
  defaultEmail: string;
  placeLabel: string | null;
}) {
  const virtualMeter = useOptionalVirtualMeter();
  const livePipeline = useLiveAiPipeline({
    active,
    backendUrl: virtualMeter?.backendUrl || API_BASE_URL,
    meterId: virtualMeter?.meterId || "VIRTUAL_METER_001",
    ticks: virtualMeter?.ticks ?? EMPTY_TICKS,
    voltage: virtualMeter?.voltage ?? 230,
    maxCapacityW: virtualMeter?.maxCapacityW ?? 4000,
    frequency: virtualMeter?.frequency ?? 50,
    appliances: virtualMeter?.appliances ?? EMPTY_APPLIANCES,
    onCompleteAnalysis: virtualMeter?.notifications?.reportAnalysis,
  });

  return (
    <div className={active ? "space-y-6" : "hidden"} aria-hidden={!active}>
      {active && (
        <PageHeader
          eyebrow="AI Energy Intelligence · Live Stream Mode"
          title="AI Energy Intelligence Dashboard"
          subtitle="Sequential Forecasting → NILM → Anomaly execution over the buffered Virtual Smart Meter stream."
        />
      )}
      <Suspense fallback={<div className="glass-panel rounded-3xl p-6 text-xs text-muted-foreground">Loading Live Smart Meter panel…</div>}>
        <LiveSmartMeterPanel
          steps={livePipeline.steps}
          running={livePipeline.running}
          error={livePipeline.error}
          notice={livePipeline.notice}
          results={livePipeline.results}
          buildingCategory={livePipeline.buildingCategory}
          onBuildingCategoryChange={livePipeline.setBuildingCategory}
          tariffInrPerKwh={livePipeline.tariffInrPerKwh}
          onTariffChange={livePipeline.setTariffInrPerKwh}
          monthlyBudgetInr={livePipeline.monthlyBudgetInr}
          onBudgetChange={livePipeline.setMonthlyBudgetInr}
          occupants={livePipeline.occupants}
          areaSqft={livePipeline.areaSqft}
          ownerName={defaultFullName || "Facility Operator"}
          ownerEmail={defaultEmail}
          locationLabel={placeLabel || "Live Meter Node"}
          autoCadenceEnabled={livePipeline.autoCadenceEnabled}
          onAutoCadenceChange={livePipeline.setAutoCadenceEnabled}
          effectiveWindowCount={livePipeline.effectiveWindowCount}
          minWindowReadings={livePipeline.minWindowReadings}
          windowReady={livePipeline.windowReady}
          onRunAnalysis={() => void livePipeline.runPipeline()}
          onCancelAnalysis={livePipeline.cancelPipeline}
          onResetBuffer={virtualMeter?.resetSimulation}
        />
      </Suspense>
    </div>
  );
}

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
  const [dataSource, setDataSource] = useState<"csv" | "live_smart_meter">("csv");
  const [hasOpenedLive, setHasOpenedLive] = useState(false);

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
  const [inspectingCsv, setInspectingCsv] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [sampleLoading, setSampleLoading] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [running, setRunning] = useState(false);
  const [pipelineError, setPipelineError] = useState<string | null>(null);
  const [jobState, setJobState] = useState<EnergyAnalysisJobResponse | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const csvInspectAbortRef = useRef<AbortController | null>(null);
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
      stopPolling();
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
    [token, stopPolling]
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      csvInspectAbortRef.current?.abort();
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
    return () => {
      stopPolling();
    };
  }, [initialJobId, token, pollJob, stopPolling, jobState?.job_id]);

  const handleClearCsv = useCallback(() => {
    csvInspectAbortRef.current?.abort();
    csvInspectAbortRef.current = null;
    setInspectingCsv(false);
    setSelectedFile(null);
    setCsvPreview(null);
    setFormError(null);
    setPipelineError(null);
  }, []);

  const handleFileChosen = useCallback(async (file: File | null) => {
    setFormError(null);
    setPipelineError(null);
    if (!file) return;
    csvInspectAbortRef.current?.abort();
    const ac = new AbortController();
    csvInspectAbortRef.current = ac;
    setSelectedFile(file);
    setCsvPreview(null);
    setInspectingCsv(true);
    try {
      const preview = await inspectCsvFile(file, { signal: ac.signal });
      if (!mountedRef.current || ac.signal.aborted) return;
      setCsvPreview(preview);
    } catch (err) {
      if ((err as Error).name === "AbortError" || !mountedRef.current) return;
      setFormError((err as Error).message || "Unable to inspect CSV file.");
    } finally {
      if (mountedRef.current && csvInspectAbortRef.current === ac) {
        setInspectingCsv(false);
        csvInspectAbortRef.current = null;
      }
    }
  }, []);

  const handleLoadSample = useCallback(
    async (kind: "hourly" | "residential_1min") => {
      setSampleLoading(kind);
      setFormError(null);
      try {
        const f = await api.fetchEnergySampleCsv(token, kind);
        if (!mountedRef.current) return;
        if (kind === "residential_1min") {
          setForm((prev) => ({ ...prev, buildingType: "House" }));
        }
        await handleFileChosen(f);
      } catch (err) {
        if (!mountedRef.current) return;
        setFormError((err as Error).message || "Unable to load sample CSV.");
      } finally {
        if (mountedRef.current) setSampleLoading(null);
      }
    },
    [token, handleFileChosen]
  );

  const validateBeforeRun = useCallback((): string | null => {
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
  }, [form, selectedFile, csvPreview]);

  const handleAnalyze = useCallback(
    async (e: React.FormEvent) => {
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
    },
    [stopPolling, validateBeforeRun, selectedFile, token, form, onJobIdChange, pollJob]
  );

  const handleStopPolling = useCallback(() => {
    stopPolling();
    setRunning(false);
    setPipelineError("Stopped client polling view; backend processing may still finish on the server.");
  }, [stopPolling]);

  const steps = jobState?.steps ?? {
    forecasting: { status: "waiting" as const, error: null },
    nilm: { status: "waiting" as const, error: null },
    recommendations: { status: "waiting" as const, error: null },
  };

  return (
    <div className="space-y-6">
      {/* Data Source Selection: CSV Dataset vs Live Smart Meter (strictly isolated modes) */}
      <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-foreground">Data Source Selection</p>
          <p className="text-xs text-muted-foreground">
            Choose between uploaded CSV datasets or the live Virtual Smart Meter stream. Modes never mix state.
          </p>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Energy analysis data source">
          <button
            type="button"
            aria-pressed={dataSource === "csv"}
            onClick={() => setDataSource("csv")}
            className={`rounded-full px-4 py-2 text-xs font-medium transition ${
              dataSource === "csv" ? "bg-glow text-black font-semibold" : "glass-pill text-muted-foreground hover:text-foreground"
            }`}
          >
            CSV Dataset
          </button>
          <button
            type="button"
            aria-pressed={dataSource === "live_smart_meter"}
            onClick={() => {
              setHasOpenedLive(true);
              setDataSource("live_smart_meter");
            }}
            className={`rounded-full px-4 py-2 text-xs font-medium transition ${
              dataSource === "live_smart_meter" ? "bg-glow text-black font-semibold" : "glass-pill text-muted-foreground hover:text-foreground"
            }`}
          >
            Live Smart Meter
          </button>
        </div>
      </div>

      {hasOpenedLive && (
        <LiveModeContainer
          active={dataSource === "live_smart_meter"}
          defaultFullName={defaultFullName}
          defaultEmail={defaultEmail}
          placeLabel={location.placeLabel}
        />
      )}

      {dataSource === "csv" && (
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
            inspectingCsv={inspectingCsv}
            dragActive={dragActive}
            setDragActive={setDragActive}
            sampleLoading={sampleLoading}
            formError={formError}
            running={running}
            pipelineError={pipelineError}
            steps={steps}
            fileInputRef={fileInputRef}
            onFileChosen={handleFileChosen}
            onClearFile={handleClearCsv}
            onLoadSample={handleLoadSample}
            onSubmit={handleAnalyze}
            onStopPolling={handleStopPolling}
          />
          {jobState?.recommendation_result && <RecommendationsResultSection rec={jobState.recommendation_result} />}
          {jobState?.summary && <FinalEnergySummarySection summary={jobState.summary} />}
          {jobState && <SubmittedUserProfileSection jobState={jobState} />}
          <Suspense fallback={null}>
            {jobState?.forecast_result && <ForecastResultSection fc={jobState.forecast_result} />}
            {jobState?.nilm_result && <NilmResultSection nilm={jobState.nilm_result} />}
          </Suspense>
        </>
      )}
    </div>
  );
}
