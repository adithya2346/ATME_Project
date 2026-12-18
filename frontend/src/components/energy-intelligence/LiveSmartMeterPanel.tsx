import { useMemo } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Play,
  Radio,
  RefreshCw,
  Square,
} from "lucide-react";
import { Eyebrow, StatusBadge } from "../EnergixBrand";
import { EmptyState, KpiCard } from "../ui/Primitives";
import { RechartsEnergyChart } from "../RechartsEnergyChart";
import { useVirtualMeter } from "../../context/VirtualMeterContext";
import {
  AUTO_CADENCE_SECONDS,
  STEP_TIMEOUT_MS,
  type LivePipelineResults,
} from "../../hooks/useLiveAiPipeline";
import type { LiveSequentialSteps, SequentialStepStatus } from "../../types/virtualMeter";

type LiveBuildingCategory = "Residential" | "Commercial" | "Office" | "Industrial";

function formatUtcTimestamp(iso: string | null): string {
  if (!iso) return "—";
  if (iso.length >= 19) {
    return `${iso.slice(11, 19)} UTC`;
  }
  return iso;
}

function StepRow({
  index,
  title,
  subtitle,
  status,
  lastUpdatedUtc,
  readingsCount,
  error,
}: {
  index: string;
  title: string;
  subtitle: string;
  status: SequentialStepStatus;
  lastUpdatedUtc: string | null;
  readingsCount: number | null;
  error: string | null;
}) {
  const borderCls =
    status === "completed"
      ? "border-glow/40 bg-glow/5"
      : status === "running"
        ? "border-forecast/50 bg-forecast/10"
        : status === "failed"
          ? "border-signal/50 bg-signal/10"
          : "border-hairline bg-background/50";

  return (
    <div className={`rounded-2xl border px-4 py-3 text-xs transition ${borderCls}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <span className="font-mono text-[11px] text-muted-foreground">{index}.</span>
            <span className="font-medium tracking-tight text-foreground">{title}</span>
          </div>
          <p className="mt-0.5 pl-6 text-[11px] text-muted-foreground">{subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-[11px]">
          {lastUpdatedUtc && (
            <span className="text-muted-foreground">
              Updated {formatUtcTimestamp(lastUpdatedUtc)}
              {readingsCount !== null ? ` · ${readingsCount} pts` : ""}
            </span>
          )}
          {status === "waiting" && (
            <span className="inline-flex items-center gap-1.5 text-muted-foreground">
              <Clock className="size-3.5" aria-hidden="true" /> Waiting for data
            </span>
          )}
          {status === "running" && (
            <span className="inline-flex items-center gap-1.5 text-forecast">
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> Running...
            </span>
          )}
          {status === "completed" && (
            <span className="inline-flex items-center gap-1.5 text-glow">
              <CheckCircle2 className="size-3.5" aria-hidden="true" /> Completed
            </span>
          )}
          {status === "failed" && (
            <span className="inline-flex items-center gap-1.5 text-signal">
              <AlertTriangle className="size-3.5" aria-hidden="true" /> Failed
            </span>
          )}
        </div>
      </div>

      {status === "failed" && error && (
        <p className="mt-2 pl-6 text-[11px] text-signal">
          {error}
        </p>
      )}
    </div>
  );
}

export function LiveSmartMeterPanel({
  steps,
  running,
  error,
  notice,
  results,
  buildingCategory,
  onBuildingCategoryChange,
  autoCadenceEnabled,
  onAutoCadenceChange,
  effectiveWindowCount,
  minWindowReadings,
  windowReady,
  onRunAnalysis,
  onCancelAnalysis,
}: {
  steps: LiveSequentialSteps;
  running: boolean;
  error: string | null;
  notice: string | null;
  results: LivePipelineResults;
  buildingCategory: LiveBuildingCategory;
  onBuildingCategoryChange: (cat: LiveBuildingCategory) => void;
  autoCadenceEnabled: boolean;
  onAutoCadenceChange: (enabled: boolean) => void;
  effectiveWindowCount: number;
  minWindowReadings: number;
  windowReady: boolean;
  onRunAnalysis: () => void;
  onCancelAnalysis: () => void;
}) {
  const {
    meterId,
    runState,
    appliances,
    totalPowerW,
    voltage,
    current,
    activeCount,
    connectionStatus,
    transmissionLogs,
    startSimulation,
  } = useVirtualMeter();

  const latestTimestamp = transmissionLogs[0]?.timestamp ?? null;
  const hasReadings = appliances.some((a) => a.status === "ON") || transmissionLogs.length > 0 || effectiveWindowCount > 0;

  const connTone =
    connectionStatus === "connected" ? "glow" : connectionStatus === "error" ? "danger" : "signal";
  const connLabel =
    connectionStatus === "connected"
      ? "Connected"
      : connectionStatus === "connecting"
        ? "Connecting..."
        : connectionStatus === "error"
          ? "Disconnected (Error)"
          : "Disconnected";

  const forecastPoints = results.forecasting?.points;
  const forecastChartPoints = useMemo(
    () =>
      (forecastPoints ?? []).map((pt) => ({
        t: pt.timestamp_utc,
        actual: null,
        forecast: pt.predicted_kwh,
      })),
    [forecastPoints],
  );

  const pipelineSummaryText = running
    ? `Sequential pipeline running: Forecasting ${steps.forecasting.status}, NILM ${steps.nilm.status}, Anomaly ${steps.anomaly.status}.`
    : `Pipeline status: Forecasting ${steps.forecasting.status}, NILM ${steps.nilm.status}, Anomaly ${steps.anomaly.status}.`;

  return (
    <div className="space-y-6">
      <section className="glass-panel rounded-3xl p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Eyebrow>Source: Virtual Smart Meter · {meterId}</Eyebrow>
              <StatusBadge tone={connTone} label={`WebSocket: ${connLabel}`} />
              <StatusBadge
                tone={windowReady ? "glow" : "signal"}
                label={`Window: ${effectiveWindowCount} / ${minWindowReadings} pts`}
              />
            </div>
            <h2 className="text-lg font-medium tracking-tight text-foreground">
              Live Smart Meter Sequential AI
            </h2>
            <p className="text-xs text-muted-foreground max-w-2xl">
              Streams live telemetry over <code className="font-mono">/api/v1/virtual-meter/ws</code> (<code className="font-mono">I = P / V</code>) and executes Forecasting → NILM → Anomaly sequentially over the buffered window.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {runState !== "running" && (
              <button
                type="button"
                onClick={startSimulation}
                className="glass-pill inline-flex h-10 items-center gap-1.5 rounded-full px-4 text-xs text-foreground hover:border-glow/40"
              >
                <Radio className="size-3.5 text-glow" aria-hidden="true" /> Connect &amp; Stream
              </button>
            )}

            {running ? (
              <button
                type="button"
                onClick={onCancelAnalysis}
                className="inline-flex h-10 items-center gap-1.5 rounded-full border border-signal/50 bg-signal/15 px-4 text-xs font-semibold text-signal hover:bg-signal/20"
              >
                <Square className="size-3.5" aria-hidden="true" /> Cancel Run
              </button>
            ) : (
              <button
                type="button"
                onClick={onRunAnalysis}
                disabled={!windowReady}
                aria-disabled={!windowReady}
                className="inline-flex h-10 items-center gap-1.5 rounded-full bg-glow px-5 text-xs font-semibold text-black hover:opacity-95 disabled:opacity-40"
              >
                <Play className="size-3.5" aria-hidden="true" /> RUN AI ANALYSIS
              </button>
            )}
          </div>
        </div>

        {/* Live Mode Contract & Controls (strictly isolated from CSV form) */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-hairline bg-background/60 px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-4 text-muted-foreground">
            <span>
              Min window: <strong className="font-mono text-foreground">{minWindowReadings} readings</strong>
            </span>
            <span>
              Timeout: <strong className="font-mono text-foreground">{STEP_TIMEOUT_MS / 1000}s / step</strong>
            </span>
            <span>
              Failure policy: <strong className="text-foreground">Stop &amp; keep completed steps</strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-muted-foreground">
              <span>Domain</span>
              <select
                aria-label="Live meter building domain"
                value={buildingCategory}
                onChange={(e) => onBuildingCategoryChange(e.target.value as LiveBuildingCategory)}
                disabled={running}
                className="rounded-lg border border-hairline bg-surface px-2.5 py-1.5 text-xs text-foreground"
              >
                <option value="Residential">Residential</option>
                <option value="Apartment" disabled hidden>Apartment</option>
                <option value="Office">Office</option>
                <option value="Commercial">Commercial</option>
                <option value="Industrial">Industrial</option>
              </select>
            </label>

            <button
              type="button"
              role="switch"
              aria-checked={autoCadenceEnabled}
              onClick={() => onAutoCadenceChange(!autoCadenceEnabled)}
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs transition ${
                autoCadenceEnabled
                  ? "border-glow/50 bg-glow/15 text-glow"
                  : "border-hairline bg-surface/60 text-muted-foreground hover:text-foreground"
              }`}
            >
              <RefreshCw className={`size-3 ${autoCadenceEnabled ? "text-glow" : ""}`} aria-hidden="true" />
              Auto-run every {AUTO_CADENCE_SECONDS}s: {autoCadenceEnabled ? "On" : "Off"}
            </button>
          </div>
        </div>

        {!windowReady && (
          <div className="rounded-2xl border border-signal/40 bg-signal/10 px-4 py-3 text-xs text-signal">
            Waiting for minimum live window: buffered{" "}
            <span className="font-mono font-semibold">{effectiveWindowCount}</span> of{" "}
            <span className="font-mono font-semibold">{minWindowReadings}</span> required readings. Start streaming in Virtual Smart Meter or click Connect &amp; Stream.
          </div>
        )}

        {/* Summary Metrics */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KpiCard label="Total Active Power" value={`${totalPowerW}`} unit="W" tone="glow" />
          <KpiCard label="Line Current (I = P / V)" value={current.toFixed(2)} unit="A" />
          <KpiCard label="Line Voltage" value={voltage.toFixed(1)} unit="V" />
          <KpiCard label="Active Appliances" value={`${activeCount} / ${appliances.length}`} />
        </div>

        {/* Live Incoming Appliance Data Table */}
        {hasReadings && appliances.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">Live Virtual Smart Meter appliance telemetry readings</caption>
              <thead>
                <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                  <th scope="col" className="py-2 pr-3">Appliance</th>
                  <th scope="col" className="py-2 pr-3">ID</th>
                  <th scope="col" className="py-2 pr-3">Status</th>
                  <th scope="col" className="py-2 pr-3 text-right">Power (W)</th>
                  <th scope="col" className="py-2 pr-3 text-right">Current (A)</th>
                  <th scope="col" className="py-2 pr-3 text-right">Voltage (V)</th>
                  <th scope="col" className="py-2 text-right">Last Ack</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {appliances.map((app) => {
                  const pW = app.status === "ON" ? app.currentPowerW : 0;
                  const amps = voltage > 0 ? pW / voltage : 0;
                  return (
                    <tr key={app.appliance_id} className="hover:bg-surface/30">
                      <td className="py-2 pr-3 font-medium text-foreground">{app.name}</td>
                      <td className="py-2 pr-3 font-mono text-muted-foreground">{app.appliance_id}</td>
                      <td className="py-2 pr-3">
                        <span
                          className={`inline-block rounded-full px-2 py-0.5 font-mono text-[10px] ${
                            app.status === "ON"
                              ? "bg-glow/15 text-glow border border-glow/40"
                              : "bg-card text-muted-foreground border border-hairline"
                          }`}
                        >
                          {app.status}
                        </span>
                      </td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{pW} W</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{amps.toFixed(2)} A</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{voltage.toFixed(1)} V</td>
                      <td className="py-2 text-right font-mono text-muted-foreground">
                        {formatUtcTimestamp(latestTimestamp)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : hasReadings ? (
          <div className="rounded-2xl border border-hairline bg-background/50 px-4 py-3 text-xs text-muted-foreground">
            Reading aggregate telemetry from the buffered server window ({effectiveWindowCount} points). Configure household appliances in My Appliances to track per-device wattage locally.
          </div>
        ) : (
          <EmptyState
            title="No live smart meter readings buffered yet"
            description="Start the simulator to accumulate at least 10 readings before running sequential Forecasting, NILM, and Anomaly detection."
            action={
              runState !== "running" ? (
                <button
                  type="button"
                  onClick={startSimulation}
                  className="inline-flex items-center gap-1.5 rounded-full bg-glow px-4 py-2 text-xs font-semibold text-black"
                >
                  <Radio className="size-3.5" aria-hidden="true" /> Connect &amp; Stream
                </button>
              ) : undefined
            }
          />
        )}
      </section>

      {/* Sequential Execution Pipeline: MODEL 1 -> MODEL 2 -> MODEL 3 */}
      <section className="glass-panel rounded-3xl p-6 space-y-3">
        <p className="sr-only" aria-live="polite">{pipelineSummaryText}</p>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-sm font-medium text-foreground">
              Sequential AI Pipeline (Forecasting → NILM → Anomaly)
            </h2>
          </div>
          <Eyebrow>Virtual Smart Meter Source</Eyebrow>
        </div>

        <StepRow
          index="01"
          title="ENERGY FORECASTING"
          subtitle="Next 24h consumption forecast via XGBoost / cold-start diurnal prior"
          status={steps.forecasting.status}
          lastUpdatedUtc={steps.forecasting.lastUpdatedUtc}
          readingsCount={steps.forecasting.readingsCount}
          error={steps.forecasting.error}
        />
        <StepRow
          index="02"
          title="NILM APPLIANCE DETECTION"
          subtitle="Estimated circuit loads from aggregate power only (zero simulator leakage)"
          status={steps.nilm.status}
          lastUpdatedUtc={steps.nilm.lastUpdatedUtc}
          readingsCount={steps.nilm.readingsCount}
          error={steps.nilm.error}
        />
        <StepRow
          index="03"
          title="ANOMALY DETECTION"
          subtitle="Trailing statistical baseline & outlier deviation independent of capacity limit"
          status={steps.anomaly.status}
          lastUpdatedUtc={steps.anomaly.lastUpdatedUtc}
          readingsCount={steps.anomaly.readingsCount}
          error={steps.anomaly.error}
        />

        {notice && (
          <div role="status" className="rounded-2xl border border-hairline bg-surface/60 px-4 py-3 text-xs text-muted-foreground">
            {notice}
          </div>
        )}

        {error && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-signal/40 bg-signal/15 px-4 py-3 text-xs text-signal">
            <span>{error}</span>
            <button
              type="button"
              onClick={onRunAnalysis}
              disabled={!windowReady || running}
              className="rounded-full border border-signal/40 bg-background px-3 py-1.5 text-foreground hover:border-glow/40 disabled:opacity-40"
            >
              Retry Pipeline
            </button>
          </div>
        )}
      </section>

      {/* Progressive Step Results (each card renders as soon as its step finishes) */}
      {(results.forecasting || results.nilm || results.anomaly_detection) && (
        <section className="space-y-5">
          {results.forecasting && (
            <div className="glass-panel rounded-3xl p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
                    01 · Energy Forecasting Result
                  </h2>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Model: <span className="font-mono text-foreground">{results.forecasting.model_name}</span> · Observed hours:{" "}
                    <span className="font-mono text-foreground">{results.forecasting.history_hours_observed}h</span>
                    {steps.forecasting.lastUpdatedUtc ? ` · Updated ${formatUtcTimestamp(steps.forecasting.lastUpdatedUtc)}` : ""}
                  </p>
                </div>
                <StatusBadge tone="forecast" label={`Trend: ${results.forecasting.trend.toUpperCase()}`} />
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <KpiCard label="Current Load" value={results.forecasting.current_power_kw.toFixed(3)} unit="kW" />
                <KpiCard
                  label="Predicted Next Hour"
                  value={results.forecasting.predicted_next_hour_kwh.toFixed(3)}
                  unit="kWh"
                  tone="forecast"
                />
                <KpiCard
                  label="Projected 24h Total"
                  value={results.forecasting.predicted_24h_total_kwh.toFixed(2)}
                  unit="kWh"
                  tone="glow"
                />
              </div>

              {forecastChartPoints.length > 0 && (
                <RechartsEnergyChart
                  data={forecastChartPoints}
                  unit="kWh"
                  height={240}
                  title="Live Stream 24-Hour Predicted Consumption Curve"
                  downloadFilename="live-smart-meter-24h-forecast.csv"
                />
              )}
            </div>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            {results.nilm && (
              <div className="glass-panel rounded-3xl p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
                      02 · NILM Appliance Disaggregation
                    </h2>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {results.nilm.model_name} ({results.nilm.model_version}) · Aggregate-only input
                    </p>
                  </div>
                  <StatusBadge tone="signal" label="Estimated (non-measured)" />
                </div>

                <div className="grid grid-cols-3 gap-3 text-xs">
                  <KpiCard label="Aggregate" value={results.nilm.aggregate_energy_kwh.toFixed(3)} unit="kWh" />
                  <KpiCard label="Est. Circuits" value={results.nilm.disaggregated_energy_kwh.toFixed(3)} unit="kWh" tone="glow" />
                  <KpiCard label="Residual" value={results.nilm.unallocated_residual_kwh.toFixed(3)} unit="kWh" />
                </div>

                <div className="space-y-2">
                  {results.nilm.comparison.map((c) => (
                    <div key={c.circuit_code} className="rounded-2xl border border-hairline bg-background/50 px-3.5 py-2.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-medium">
                        <span className="text-foreground">{c.display_name}</span>
                        <span className="font-mono text-[11px] text-glow">
                          AI Est: {c.ai_predicted_state} · {c.ai_predicted_power_w} W
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap justify-between gap-2 font-mono text-[11px] text-muted-foreground">
                        <span>Simulator Ref ({c.simulator_actual_state}): {c.simulator_actual_power_w} W</span>
                        <span>is_measured: {String(c.is_measured)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {results.anomaly_detection && (
              <div className="glass-panel rounded-3xl p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
                      03 · Anomaly Detection Result
                    </h2>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      Timestamp: <span className="font-mono text-foreground">{formatUtcTimestamp(results.anomaly_detection.timestamp)}</span>
                    </p>
                  </div>
                  <StatusBadge
                    tone={results.anomaly_detection.anomaly_detected ? "danger" : "glow"}
                    label={results.anomaly_detection.anomaly_detected ? "Anomaly Detected" : "Normal"}
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <KpiCard
                    label="Anomaly Score"
                    value={results.anomaly_detection.anomaly_score.toFixed(4)}
                    tone={results.anomaly_detection.anomaly_detected ? "signal" : "glow"}
                  />
                  <KpiCard
                    label="Model Alerts"
                    value={`${results.anomaly_detection.alerts_count}`}
                    unit="events"
                  />
                </div>

                <p className="rounded-2xl border border-hairline bg-background/50 p-3.5 text-xs leading-relaxed text-muted-foreground">
                  {results.anomaly_detection.possible_cause}
                </p>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
