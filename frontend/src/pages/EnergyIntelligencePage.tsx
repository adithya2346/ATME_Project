import React, { useCallback, useEffect, useRef, useState } from "react";
import { AnalysisInputForm } from "../components/energy-intelligence/AnalysisInputForm";
import { ForecastResultSection } from "../components/energy-intelligence/ForecastResultSection";
import { NilmResultSection } from "../components/energy-intelligence/NilmResultSection";
import {
  FinalEnergySummarySection,
  RecommendationsResultSection,
  SubmittedUserProfileSection,
} from "../components/energy-intelligence/SummaryAndRecommendationsSection";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { ApiError, api } from "../lib/api";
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

  return (
    <div className="space-y-6">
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
    </div>
  );
}
