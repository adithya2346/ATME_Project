import React from "react";
import { CheckCircle2, Clock, FileSpreadsheet, Loader2, Sparkles, Trash2, Upload, XCircle, Zap } from "lucide-react";
import { formatBytes } from "../../lib/csvPreview";
import { StatusBadge } from "../EnergixBrand";
import { KpiCard } from "../ui/Primitives";
import type {
  CsvClientPreview,
  EnergyStepState,
  EnergyUserDetailsForm,
  PipelineBuildingType,
  PipelineStepStatus,
} from "../../types/energyAnalysis";

const BUILDING_OPTIONS: PipelineBuildingType[] = ["House", "Apartment", "Office", "College", "Commercial"];

function StepBadge({
  label,
  stepNumber,
  status,
  error,
}: {
  label: string;
  stepNumber: number;
  status: PipelineStepStatus;
  error?: string | null;
}) {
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
        <p className="mt-1 text-[11px] text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export interface AnalysisInputFormProps {
  form: EnergyUserDetailsForm;
  setForm: React.Dispatch<React.SetStateAction<EnergyUserDetailsForm>>;
  activePlaceLabel: string | null;
  csvPreview: CsvClientPreview | null;
  inspectingCsv?: boolean;
  dragActive: boolean;
  setDragActive: (active: boolean) => void;
  sampleLoading: string | null;
  formError: string | null;
  running: boolean;
  pipelineError: string | null;
  steps: {
    forecasting: EnergyStepState;
    nilm: EnergyStepState;
    recommendations: EnergyStepState;
  };
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  onFileChosen: (file: File | null) => Promise<void>;
  onClearFile?: () => void;
  onLoadSample: (kind: "hourly" | "residential_1min") => Promise<void>;
  onSubmit: (e: React.FormEvent) => Promise<void>;
  onStopPolling?: () => void;
}

function formatCadenceLabel(seconds: number | null): string {
  if (seconds === null) return "—";
  if (seconds < 60) return `${seconds}s`;
  if (seconds % 60 === 0 && seconds < 3600) return `${seconds / 60} min (${seconds}s)`;
  if (seconds === 3600) return "1 hour (3,600s)";
  return `${seconds}s`;
}

export function AnalysisInputForm({
  form,
  setForm,
  activePlaceLabel,
  csvPreview,
  inspectingCsv = false,
  dragActive,
  setDragActive,
  sampleLoading,
  formError,
  running,
  pipelineError,
  steps,
  fileInputRef,
  onFileChosen,
  onClearFile,
  onLoadSample,
  onSubmit,
  onStopPolling,
}: AnalysisInputFormProps) {
  return (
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
        {activePlaceLabel && (
          <button
            type="button"
            onClick={() => setForm((p) => ({ ...p, location: activePlaceLabel || p.location }))}
            className="min-h-[36px] rounded-xl border border-hairline bg-card/60 px-3 py-1.5 text-xs text-foreground hover:border-glow/40"
          >
            Use Active Location ({activePlaceLabel})
          </button>
        )}
      </div>

      <form onSubmit={(e) => void onSubmit(e)} className="mt-6 space-y-6">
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

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-foreground">Electricity Consumption CSV Upload</span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={sampleLoading !== null}
                onClick={() => void onLoadSample("residential_1min")}
                className="min-h-[36px] rounded-xl border border-hairline px-3 py-1.5 text-xs hover:border-glow/40 disabled:opacity-50"
              >
                {sampleLoading === "residential_1min" ? "Loading 1-Min UCI..." : "Load Sample 1-Min Residential CSV (All 3 Models)"}
              </button>
              <button
                type="button"
                disabled={sampleLoading !== null}
                onClick={() => void onLoadSample("hourly")}
                className="min-h-[36px] rounded-xl border border-hairline px-3 py-1.5 text-xs hover:border-glow/40 disabled:opacity-50"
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
              void onFileChosen(f);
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
              Limits: <strong className="text-foreground">max 5 MB</strong> &amp; <strong className="text-foreground">120,000 rows</strong> · Resolution: <strong className="text-foreground">hourly or finer (&le; 3,600s)</strong>.
              <br />
              Time column: <code className="text-foreground">timestamp_utc / timestamp / datetime / time</code> or <code className="text-foreground">Date + Time</code> · Consumption:{" "}
              <code className="text-foreground">energy_kwh / kwh / global_active_power / power_kw / power_w / value</code>.
            </p>
            <input
              ref={fileInputRef}
              aria-label="Upload electricity CSV"
              type="file"
              accept=".csv,text/csv"
              tabIndex={-1}
              className="sr-only"
              onChange={(e) => {
                const picked = e.target.files?.[0] ?? null;
                e.target.value = "";
                void onFileChosen(picked);
              }}
            />
            <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
              <button
                type="button"
                disabled={inspectingCsv || running}
                onClick={() => fileInputRef.current?.click()}
                className="min-h-[36px] rounded-xl border border-hairline bg-background px-4 py-1.5 text-xs font-medium text-foreground hover:border-glow/40 disabled:opacity-50"
              >
                Browse CSV File
              </button>
              {csvPreview && onClearFile && (
                <button
                  type="button"
                  disabled={running}
                  onClick={onClearFile}
                  className="min-h-[36px] inline-flex items-center gap-1 rounded-xl border border-hairline bg-background px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground disabled:opacity-50"
                >
                  <Trash2 className="size-3.5" aria-hidden="true" /> Clear CSV
                </button>
              )}
            </div>
          </div>

          {inspectingCsv && (
            <div role="status" className="flex items-center gap-2 rounded-2xl border border-forecast/40 bg-forecast/10 px-4 py-3 text-xs text-forecast">
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              <span>Parsing CSV schema &amp; running data-quality checks…</span>
            </div>
          )}

          {csvPreview && (
            <div className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 font-medium text-foreground">
                  <FileSpreadsheet className="size-4 text-glow shrink-0" aria-hidden="true" />
                  <span>{csvPreview.filename}</span>
                  <span className="font-mono text-[11px] text-muted-foreground">({formatBytes(csvPreview.fileSizeBytes)})</span>
                  <StatusBadge
                    tone={csvPreview.valid ? "glow" : "signal"}
                    label={csvPreview.valid ? "Validated" : "Validation Failed"}
                  />
                </div>
                <div className="flex flex-wrap gap-3 font-mono text-[11px] text-muted-foreground">
                  <span>Rows: {csvPreview.rowCount}</span>
                  <span>Missing/Invalid: {csvPreview.missingValueCount}</span>
                  {csvPreview.detectedTimestampCol && <span>Time: {csvPreview.detectedTimestampCol}</span>}
                  {csvPreview.detectedValueCol && (
                    <span>
                      Value: {csvPreview.detectedValueCol}
                      {csvPreview.detectedValueUnit ? ` (${csvPreview.detectedValueUnit})` : ""}
                    </span>
                  )}
                </div>
              </div>

              {csvPreview.quality && (
                <div className="space-y-2 border-t border-hairline pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                    <span className="font-mono uppercase tracking-wider">Client Data-Quality Report</span>
                    <span className="font-mono">
                      Parser: {csvPreview.quality.parsedVia === "worker" ? "Papa Parse (Web Worker)" : "Papa Parse (Direct)"}
                      {csvPreview.quality.startUtc && csvPreview.quality.endUtc
                        ? ` · ${csvPreview.quality.startUtc.slice(0, 16)} → ${csvPreview.quality.endUtc.slice(0, 16)} UTC`
                        : ""}
                    </span>
                  </div>
                  <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
                    <KpiCard label="Valid Rows" value={`${csvPreview.quality.validRows}`} tone={csvPreview.quality.validRows >= 2 ? "glow" : "signal"} />
                    <KpiCard label="Sampling Interval" value={formatCadenceLabel(csvPreview.quality.samplingIntervalSeconds)} />
                    <KpiCard
                      label="Missing / Invalid"
                      value={`${csvPreview.quality.missingValues + csvPreview.quality.invalidTimestamps}`}
                      tone={csvPreview.quality.missingValues + csvPreview.quality.invalidTimestamps > 0 ? "signal" : "neutral"}
                    />
                    <KpiCard
                      label="Duplicate Timestamps"
                      value={`${csvPreview.quality.duplicateTimestamps}`}
                      tone={csvPreview.quality.duplicateTimestamps > 0 ? "signal" : "neutral"}
                    />
                    <KpiCard
                      label="Time Gaps"
                      value={`${csvPreview.quality.gapCount}`}
                      tone={csvPreview.quality.gapCount > 0 ? "signal" : "neutral"}
                    />
                  </div>
                </div>
              )}

              {csvPreview.error ? (
                <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-destructive">
                  {csvPreview.error}
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left font-mono text-[11px]">
                    <caption className="sr-only">CSV first 5 data rows preview</caption>
                    <thead>
                      <tr className="border-b border-hairline text-muted-foreground">
                        {csvPreview.headers.slice(0, 6).map((h) => (
                          <th key={h} scope="col" className="py-1.5 pr-3">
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

        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={running || inspectingCsv}
              className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 rounded-2xl bg-glow px-6 py-3 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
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
            {running && onStopPolling && (
              <button
                type="button"
                onClick={onStopPolling}
                className="min-h-[44px] rounded-2xl border border-hairline px-4 py-2 text-xs text-muted-foreground hover:text-foreground"
              >
                Stop Waiting (Server Continues)
              </button>
            )}
          </div>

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
  );
}
