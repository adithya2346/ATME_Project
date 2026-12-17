import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Cpu,
  FileSpreadsheet,
  Loader2,
  Sparkles,
  TrendingUp,
  Upload,
  User,
  XCircle,
  Zap,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RechartsEnergyChart } from "../components/RechartsEnergyChart";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { ApiError, api } from "../lib/api";
import { formatBytes, inspectCsvFile } from "../lib/csvPreview";
import type {
  CsvClientPreview,
  EnergyAnalysisJobResponse,
  EnergyUserDetailsForm,
  PipelineBuildingType,
  PipelineStepStatus,
} from "../types/energyAnalysis";

const DARK_TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "#111a16",
  borderColor: "rgba(244, 245, 240, 0.14)",
  borderRadius: "0.75rem",
  color: "#F4F5F0",
  fontSize: "12px",
};

const BUILDING_OPTIONS: PipelineBuildingType[] = ["House", "Apartment", "Office", "College", "Commercial"];

function StepBadge({ label, stepNumber, status, error }: { label: string; stepNumber: number; status: PipelineStepStatus; error?: string | null }) {
  const tone =
    status === "completed"
      ? "border-glow/40 bg-glow/10 text-glow"
      : status === "processing"
      ? "border-amber/50 bg-amber/10 text-amber"
      : status === "failed"
      ? "border-destructive/50 bg-destructive/10 text-destructive"
      : "border-hairline bg-card/50 text-muted-foreground";

  const statusText =
    status === "completed"
      ? "Completed"
      : status === "processing"
      ? "Processing"
      : status === "failed"
      ? "Failed"
      : "Waiting";

  return (
    <div className={`rounded-2xl border p-3.5 transition ${tone}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider">Step {stepNumber}</span>
        <span className="inline-flex items-center gap-1 text-xs font-semibold">
          {status === "completed" && <CheckCircle2 className="size-3.5" aria-hidden="true" />}
          {status === "processing" && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
          {status === "failed" && <XCircle className="size-3.5" aria-hidden="true" />}
          {status === "waiting" && <Clock className="size-3.5" aria-hidden="true" />}
          {statusText}
        </span>
      </div>
      <div className="mt-1 text-sm font-semibold text-foreground">{label}</div>
      {error && (
        <p role="alert" className="mt-1 text-[11px] text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

function PriorityPill({ priority }: { priority: "High" | "Medium" | "Low" }) {
  const cls =
    priority === "High"
      ? "border-destructive/40 bg-destructive/10 text-destructive"
      : priority === "Medium"
      ? "border-amber/40 bg-amber/10 text-amber"
      : "border-hairline bg-surface/60 text-muted-foreground";
  return <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${cls}`}>{priority}</span>;
}

export default function EnergyIntelligencePage({
  token,
  defaultFullName = "",
  defaultEmail = "",
}: {
  token: string;
  defaultFullName?: string;
  defaultEmail?: string;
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
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
      }
    };
  }, []);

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

  const pollJob = async (jobId: string) => {
    if (!mountedRef.current) return;
    try {
      const snap = await api.getEnergyAnalysisJob(token, jobId);
      if (!mountedRef.current) return;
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
      if (!mountedRef.current) return;
      setRunning(false);
      setPipelineError((err as Error).message || "Lost connection while polling AI pipeline progress.");
    }
  };

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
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
  const fc = jobState?.forecast_result ?? null;
  const nilm = jobState?.nilm_result ?? null;
  const rec = jobState?.recommendation_result ?? null;
  const summary = jobState?.summary ?? null;

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-3xl p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-glow font-mono text-[11px] uppercase tracking-wider">
              <Sparkles className="size-3.5" aria-hidden="true" /> End-to-End Sequential AI Pipeline
            </div>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">
              AI Energy Intelligence Dashboard
            </h1>
            <p className="mt-1 text-xs text-muted-foreground">
              Enter your facility profile, upload electricity meter CSV data, and run XGBoost Forecasting → Causal CNN NILM → AI Optimization sequentially on one screen.
            </p>
          </div>
          {location.placeLabel && (
            <button
              type="button"
              onClick={() => setForm((p) => ({ ...p, location: location.placeLabel || p.location }))}
              className="rounded-xl border border-hairline bg-card/60 px-3 py-1.5 text-xs text-foreground hover:border-glow/40"
            >
              Use Active Location ({location.placeLabel})
            </button>
          )}
        </div>

        <form onSubmit={handleAnalyze} className="mt-6 space-y-6">
          {/* PHASE 1: USER & BUILDING INPUT FORM */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <label className="space-y-1">
              <span className="text-muted-foreground">Full Name</span>
              <input
                required
                value={form.fullName}
                onChange={(e) => setForm((p) => ({ ...p, fullName: e.target.value }))}
                placeholder="Deekshith G"
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Email Address</span>
              <input
                required
                type="email"
                value={form.email}
                onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
                placeholder="user@energix.local"
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Building Type</span>
              <select
                value={form.buildingType}
                onChange={(e) => setForm((p) => ({ ...p, buildingType: e.target.value as PipelineBuildingType }))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-foreground"
              >
                {BUILDING_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Number of Occupants</span>
              <input
                required
                type="number"
                min={1}
                value={form.occupants}
                onChange={(e) => setForm((p) => ({ ...p, occupants: Number(e.target.value) }))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Building Area (Square Feet)</span>
              <input
                required
                type="number"
                min={1}
                step="any"
                value={form.areaSqft}
                onChange={(e) => setForm((p) => ({ ...p, areaSqft: Number(e.target.value) }))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Location</span>
              <input
                required
                value={form.location}
                onChange={(e) => setForm((p) => ({ ...p, location: e.target.value }))}
                placeholder="City, Region"
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Electricity Tariff (₹ per kWh)</span>
              <input
                required
                type="number"
                min={0}
                step="0.1"
                value={form.tariffInrPerKwh}
                onChange={(e) => setForm((p) => ({ ...p, tariffInrPerKwh: Number(e.target.value) }))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums text-foreground"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Monthly Electricity Budget (₹)</span>
              <input
                required
                type="number"
                min={0}
                step="50"
                value={form.monthlyBudgetInr}
                onChange={(e) => setForm((p) => ({ ...p, monthlyBudgetInr: Number(e.target.value) }))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums text-foreground"
              />
            </label>
          </div>

          {/* DRAG & DROP CSV UPLOAD */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-foreground">Electricity Consumption CSV Upload</span>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={sampleLoading !== null}
                  onClick={() => void handleLoadSample("residential_1min")}
                  className="rounded-xl border border-hairline px-3 py-1.5 text-xs hover:border-glow/40 disabled:opacity-50"
                >
                  {sampleLoading === "residential_1min" ? "Loading 1-Min UCI..." : "Load Sample 1-Min Residential CSV (All 3 Models)"}
                </button>
                <button
                  type="button"
                  disabled={sampleLoading !== null}
                  onClick={() => void handleLoadSample("hourly")}
                  className="rounded-xl border border-hairline px-3 py-1.5 text-xs hover:border-glow/40 disabled:opacity-50"
                >
                  {sampleLoading === "hourly" ? "Loading Hourly..." : "Load Sample Hourly CSV (8 Days)"}
                </button>
              </div>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const f = e.dataTransfer.files?.[0] ?? null;
                void handleFileChosen(f);
              }}
              className={`rounded-2xl border-2 border-dashed p-5 text-center transition ${
                dragActive ? "border-glow bg-glow/10" : "border-hairline bg-card/40 hover:border-glow/40"
              }`}
            >
              <Upload className="mx-auto size-6 text-glow" aria-hidden="true" />
              <p className="mt-2 text-xs font-medium text-foreground">
                Drag and drop your consumption CSV here, or browse from disk
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                Accepts <code className="text-foreground">timestamp / timestamp_utc</code> +{" "}
                <code className="text-foreground">kwh / energy_kwh / global_active_power / power_w</code> (max 5 MB). 1-minute residential CSVs unlock full CNN NILM circuit detection.
              </p>
              <input
                ref={fileInputRef}
                aria-label="Upload electricity CSV"
                type="file"
                accept=".csv,text/csv"
                className="sr-only"
                onChange={(e) => {
                  const picked = e.target.files?.[0] ?? null;
                  e.target.value = "";
                  void handleFileChosen(picked);
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="mt-3 rounded-xl border border-hairline bg-background px-4 py-1.5 text-xs font-medium text-foreground hover:border-glow/40"
              >
                Browse CSV File
              </button>
            </div>

            {csvPreview && (
              <div className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-medium text-foreground">
                    <FileSpreadsheet className="size-4 text-glow shrink-0" aria-hidden="true" />
                    <span>{csvPreview.filename}</span>
                    <span className="font-mono text-[11px] text-muted-foreground">({formatBytes(csvPreview.fileSizeBytes)})</span>
                  </div>
                  <div className="flex flex-wrap gap-2 font-mono text-[11px] text-muted-foreground">
                    <span>Rows: {csvPreview.rowCount}</span>
                    <span>Missing/Invalid: {csvPreview.missingValueCount}</span>
                    {csvPreview.detectedTimestampCol && <span>Time: {csvPreview.detectedTimestampCol}</span>}
                    {csvPreview.detectedValueCol && <span>Value: {csvPreview.detectedValueCol}</span>}
                  </div>
                </div>

                {csvPreview.error ? (
                  <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-destructive">
                    {csvPreview.error}
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left font-mono text-[11px]">
                      <thead>
                        <tr className="border-b border-hairline text-muted-foreground">
                          {csvPreview.headers.slice(0, 6).map((h) => (
                            <th key={h} className="py-1.5 pr-3">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {csvPreview.previewRows.map((row, idx) => (
                          <tr key={idx} className="border-b border-hairline/40">
                            {csvPreview.headers.slice(0, 6).map((h) => (
                              <td key={h} className="py-1 pr-3 tabular-nums">
                                {row[h] || "—"}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {formError && (
              <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
                {formError}
              </div>
            )}
          </div>

          {/* PHASE 2: ACTION BUTTON & SEQUENTIAL STEP TRACKER */}
          <div className="space-y-4">
            <button
              type="submit"
              disabled={running}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-2xl bg-glow px-6 py-3 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
            >
              {running ? (
                <>
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  RUNNING SEQUENTIAL AI MODELS…
                </>
              ) : (
                <>
                  <Zap className="size-4" aria-hidden="true" />
                  ANALYZE ENERGY CONSUMPTION
                </>
              )}
            </button>

            <div aria-live="polite" className="grid gap-3 md:grid-cols-3">
              <StepBadge stepNumber={1} label="Forecasting (XGBoost)" status={steps.forecasting.status} error={steps.forecasting.error} />
              <StepBadge stepNumber={2} label="NILM Appliance Detection" status={steps.nilm.status} error={steps.nilm.error} />
              <StepBadge stepNumber={3} label="AI Recommendations" status={steps.recommendations.status} error={steps.recommendations.error} />
            </div>

            {pipelineError && (
              <div role="alert" className="rounded-2xl border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs text-destructive">
                {pipelineError}
              </div>
            )}
          </div>
        </form>
      </div>

      {/* SECTION 1: USER INFORMATION */}
      {jobState && (
        <section aria-label="User Information" className="glass-panel rounded-3xl p-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <User className="size-4 text-glow" aria-hidden="true" />
            <span>Section 1: Submitted User &amp; Building Profile</span>
          </div>
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-2xl border border-hairline bg-card/50 p-3">
              <dt className="text-muted-foreground">Owner / Contact</dt>
              <dd className="mt-1 font-semibold text-foreground">{jobState.user_details.full_name}</dd>
              <dd className="text-muted-foreground">{jobState.user_details.email}</dd>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-3">
              <dt className="text-muted-foreground">Facility &amp; Domain</dt>
              <dd className="mt-1 font-semibold text-foreground">
                {jobState.user_details.building_type} → {jobState.user_details.normalized_category}
              </dd>
              <dd className="text-muted-foreground">
                {jobState.user_details.occupants} occupants · {jobState.user_details.area_sqft.toLocaleString("en-IN")} sq ft ({jobState.user_details.floor_area_m2} m²)
              </dd>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-3">
              <dt className="text-muted-foreground">Location &amp; Tariff</dt>
              <dd className="mt-1 font-semibold text-foreground">{jobState.user_details.location}</dd>
              <dd className="font-mono tabular-nums text-muted-foreground">
                ₹{jobState.user_details.tariff_inr_per_kwh.toFixed(2)}/kWh · Budget ₹{jobState.user_details.monthly_budget_inr.toLocaleString("en-IN")}
              </dd>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-3">
              <dt className="text-muted-foreground">Uploaded Telemetry</dt>
              <dd className="mt-1 font-semibold text-foreground">{jobState.csv_metadata.filename}</dd>
              <dd className="font-mono text-muted-foreground">
                {jobState.csv_metadata.valid_rows} valid rows · {jobState.csv_metadata.sampling_interval_seconds}s ({jobState.csv_metadata.value_source_unit})
              </dd>
            </div>
          </dl>
        </section>
      )}

      {/* SECTION 2: FORECASTING RESULTS (APPEARS IMMEDIATELY WHEN STEP 1 COMPLETES) */}
      {fc && (
        <section aria-label="Forecasting Results" className="glass-panel rounded-3xl p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <TrendingUp className="size-4 text-glow" aria-hidden="true" />
              <span>Section 2: XGBoost Energy Consumption Forecast</span>
            </div>
            <span className="rounded-full border border-glow/40 bg-glow/10 px-3 py-0.5 font-mono text-[10px] uppercase text-glow">
              Model: {fc.model_used} ({fc.history_hours_used}h input)
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-2xl border border-hairline bg-card/50 p-4">
              <div className="text-muted-foreground">Next 24h Forecast</div>
              <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {fc.next_24h_total_kwh.toFixed(2)} kWh
              </div>
              <div className="mt-1 text-muted-foreground">Est. 24h bill: ₹{fc.expected_24h_bill_inr.toFixed(2)}</div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-4">
              <div className="text-muted-foreground">Next 7-Day Forecast</div>
              <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {fc.next_7d_total_kwh !== null ? `${fc.next_7d_total_kwh.toFixed(1)} kWh` : "Requires 168h"}
              </div>
              <div className="mt-1 text-muted-foreground">{fc.seven_day_note}</div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-4">
              <div className="text-muted-foreground">Expected Monthly Bill</div>
              <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
                ₹{fc.expected_monthly_bill_inr.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
              </div>
              <div className="mt-1 text-muted-foreground">
                ~{fc.expected_monthly_kwh.toFixed(0)} kWh · Trend: {fc.trend} ({fc.trend_delta_pct >= 0 ? "+" : ""}
                {fc.trend_delta_pct.toFixed(1)}%)
              </div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/50 p-4">
              <div className="text-muted-foreground">Peak Consumption Period</div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-amber">
                {fc.peak_period.predicted_kwh.toFixed(2)} kWh
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted-foreground">{fc.peak_period.timestamp_utc}</div>
            </div>
          </div>

          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Historical vs Predicted Consumption (kWh)
            </h3>
            <RechartsEnergyChart
              data={fc.historical_vs_forecast.map((pt) => ({
                t: pt.timestamp_utc,
                actual: pt.actual_kwh,
                forecast: pt.predicted_kwh,
              }))}
              height={280}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-hairline bg-card/40 p-4">
              <h3 className="mb-3 flex items-center gap-1.5 text-xs font-semibold text-foreground">
                <BarChart3 className="size-3.5 text-glow" aria-hidden="true" /> Next 24-Hour Hourly Forecast (kWh)
              </h3>
              <div style={{ width: "100%", height: 220 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={fc.hourly_forecast.map((p) => ({ hour: p.timestamp_utc.slice(11, 16), kwh: p.predicted_kwh }))}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="hour" tick={{ fill: "#9aa89e", fontSize: 10 }} />
                    <YAxis tick={{ fill: "#9aa89e", fontSize: 10 }} />
                    <Tooltip contentStyle={DARK_TOOLTIP_STYLE} />
                    <Bar dataKey="kwh" name="Predicted kWh" fill="#2ee59d" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-2xl border border-hairline bg-card/40 p-4">
              <h3 className="mb-3 flex items-center gap-1.5 text-xs font-semibold text-foreground">
                <BarChart3 className="size-3.5 text-glow" aria-hidden="true" /> Daily Consumption Projection (kWh)
              </h3>
              <div style={{ width: "100%", height: 220 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={fc.daily_forecast}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="date" tick={{ fill: "#9aa89e", fontSize: 10 }} />
                    <YAxis tick={{ fill: "#9aa89e", fontSize: 10 }} />
                    <Tooltip contentStyle={DARK_TOOLTIP_STYLE} />
                    <Bar dataKey="predicted_kwh" name="Daily kWh" fill="#60a5fa" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </section>
      )}

      {/* SECTION 3: NILM RESULTS (APPEARS IMMEDIATELY WHEN STEP 2 COMPLETES) */}
      {nilm && (
        <section aria-label="NILM Appliance Detection Results" className="glass-panel rounded-3xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Cpu className="size-4 text-glow" aria-hidden="true" />
              <span>Section 3: NILM Appliance-Level Circuit Disaggregation</span>
            </div>
            <span className="rounded-full border border-hairline bg-surface/60 px-3 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
              Estimated (is_measured=false) · {nilm.capability_label}
            </span>
          </div>

          <p className="text-xs text-muted-foreground">{nilm.provenance_disclosure}</p>

          {!nilm.eligible ? (
            <div role="status" className="rounded-2xl border border-amber/35 bg-amber/10 p-4 text-xs space-y-2">
              <p className="font-semibold text-foreground">
                NILM Disaggregation Not Applicable ({nilm.status_code}) — Zero Fabricated Appliance Numbers
              </p>
              <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
                {nilm.reasons.map((r, idx) => (
                  <li key={idx}>{r}</li>
                ))}
              </ul>
              <p className="text-[11px] text-muted-foreground">
                Tip: Use &ldquo;Load Sample 1-Min Residential CSV&rdquo; above (or upload 1-minute residential telemetry) to run live CausalSeq2PointCNN disaggregation across Kitchen, Laundry/Fridge, and HVAC/Water Heater circuits.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="grid gap-3 md:grid-cols-4 text-xs">
                {nilm.summary_by_circuit.map((c) => (
                  <div key={c.appliance_type_code} className="rounded-2xl border border-hairline bg-card/55 p-4 space-y-1">
                    <div className="text-[11px] font-mono uppercase text-muted-foreground">{c.appliance_type_code}</div>
                    <div className="font-semibold text-foreground">{c.display_name}</div>
                    <div className="font-mono text-xl font-semibold tabular-nums text-glow">
                      {c.estimated_energy_kwh.toFixed(3)} kWh
                    </div>
                    <div className="font-mono text-[11px] text-muted-foreground">
                      {(c.share_of_aggregate * 100).toFixed(1)}% of total · Peak {c.peak_power_w.toFixed(0)} W
                    </div>
                    {c.active_intervals > 0 && (
                      <div className="text-[11px] text-muted-foreground">
                        Active intervals: {c.active_intervals} / {c.total_intervals} min
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="rounded-2xl border border-hairline bg-card/40 p-4">
                <h3 className="mb-3 text-xs font-semibold text-foreground">
                  Estimated Circuit Contribution (% Share of Total Aggregate Consumption)
                </h3>
                <div style={{ width: "100%", height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={nilm.summary_by_circuit.map((c) => ({
                        circuit: c.display_name.split("(")[0].trim(),
                        pct: Number((c.share_of_aggregate * 100).toFixed(1)),
                        kwh: c.estimated_energy_kwh,
                      }))}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                      <XAxis dataKey="circuit" tick={{ fill: "#9aa89e", fontSize: 11 }} />
                      <YAxis tick={{ fill: "#9aa89e", fontSize: 11 }} unit="%" />
                      <Tooltip contentStyle={DARK_TOOLTIP_STYLE} />
                      <Bar dataKey="pct" name="Share (%)" fill="#2ee59d" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {nilm.events.length > 0 && (
                <div className="rounded-2xl border border-hairline bg-card/40 p-4 text-xs">
                  <h3 className="mb-2 font-semibold text-foreground">Detected Circuit Operating Patterns (Latest Cycles)</h3>
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {nilm.events.slice(0, 6).map((ev, i) => (
                      <div key={i} className="rounded-xl border border-hairline bg-background/50 p-2.5">
                        <div className="font-medium text-foreground">{ev.display_name}</div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          {ev.start_utc.slice(11, 16)}–{ev.end_utc.slice(11, 16)} UTC ({ev.duration_intervals}m) · {ev.estimated_energy_kwh.toFixed(3)} kWh
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* SECTION 4: AI RECOMMENDATIONS (APPEARS IMMEDIATELY WHEN STEP 3 COMPLETES) */}
      {rec && (
        <section aria-label="AI Energy Recommendations" className="glass-panel rounded-3xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Zap className="size-4 text-glow" aria-hidden="true" />
              <span>Section 4: Personalized AI Energy Recommendations</span>
            </div>
            <span className="font-mono text-xs text-glow">
              Potential Monthly Savings: {rec.potential_monthly_saving_kwh.toFixed(1)} kWh (₹
              {rec.potential_monthly_saving_inr.toLocaleString("en-IN")} · -{rec.potential_reduction_pct.toFixed(1)}%)
            </span>
          </div>

          {rec.high_consumption_warnings.length > 0 && (
            <div className="space-y-2">
              {rec.high_consumption_warnings.map((w) => (
                <div key={w.appliance_type_code} role="status" className="flex items-start gap-2.5 rounded-2xl border border-amber/40 bg-amber/10 p-3 text-xs">
                  <AlertTriangle className="size-4 text-amber shrink-0 mt-0.5" aria-hidden="true" />
                  <div>
                    <span className="font-semibold text-foreground">High-Consumption Warning: </span>
                    <span className="text-muted-foreground">{w.message}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {rec.recommendations.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No excess overnight, weekend, or peak-circuit anomalies exceeded optimization thresholds in this upload.
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {rec.recommendations.map((item, idx) => (
                <article key={idx} className="rounded-2xl border border-hairline bg-card/55 p-4 text-xs space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-foreground">{item.title}</h3>
                    <PriorityPill priority={item.priority} />
                  </div>
                  <p className="text-muted-foreground">{item.reason}</p>
                  <div className="rounded-xl border border-hairline/70 bg-background/40 p-2.5 text-[11px]">
                    <span className="font-medium text-foreground">Suggested Schedule: </span>
                    <span className="text-muted-foreground">{item.recommended_schedule}</span>
                  </div>
                  <div className="flex flex-wrap gap-4 font-mono text-[11px] tabular-nums text-glow">
                    <span>Save ~{item.estimated_monthly_saving_kwh.toFixed(1)} kWh/mo</span>
                    <span>Save ~₹{item.estimated_monthly_saving_inr.toLocaleString("en-IN")}/mo</span>
                    <span>-{item.consumption_reduction_pct.toFixed(1)}%</span>
                  </div>
                </article>
              ))}
            </div>
          )}

          <p className="text-[11px] text-muted-foreground">{rec.disclaimer}</p>
        </section>
      )}

      {/* SECTION 5: FINAL ENERGY SUMMARY */}
      {summary && (
        <section aria-label="Final Energy Summary" className="glass-panel rounded-3xl p-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Activity className="size-4 text-glow" aria-hidden="true" />
            <span>Section 5: Final Energy Intelligence Summary</span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
            <div className="rounded-2xl border border-hairline bg-card/55 p-4">
              <div className="text-muted-foreground">Total Historical Load</div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
                {summary.total_historical_kwh.toFixed(2)} kWh
              </div>
              <div className="text-[11px] text-muted-foreground">{summary.analysis_span_days} days uploaded</div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/55 p-4">
              <div className="text-muted-foreground">Next 24h Forecast</div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
                {summary.next_24h_forecast_kwh.toFixed(2)} kWh
              </div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/55 p-4">
              <div className="text-muted-foreground">Highest Consuming Driver</div>
              <div className="mt-1 font-medium text-foreground">{summary.highest_consuming_segment}</div>
            </div>
            <div className="rounded-2xl border border-hairline bg-card/55 p-4">
              <div className="text-muted-foreground">Est. Monthly Bill</div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
                ₹{summary.estimated_monthly_bill_inr.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
              </div>
              <div className="text-[11px] text-muted-foreground">
                Budget ₹{summary.monthly_budget_inr.toLocaleString("en-IN")} ({summary.budget_status.replace("_", " ")})
              </div>
            </div>
            <div className="rounded-2xl border border-glow/30 bg-glow/5 p-4">
              <div className="text-muted-foreground">Potential Savings</div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-glow">
                ₹{summary.potential_monthly_saving_inr.toLocaleString("en-IN")}
              </div>
              <div className="text-[11px] text-glow">
                {summary.potential_monthly_saving_kwh.toFixed(1)} kWh/mo (-{summary.potential_reduction_pct.toFixed(1)}%)
              </div>
            </div>
          </div>

          <ul className="space-y-1.5 text-xs text-muted-foreground list-disc pl-5">
            {summary.efficiency_insights.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
