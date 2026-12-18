import { Activity, AlertTriangle, CheckCircle2, Loader2, Play, Radio, RefreshCw } from "lucide-react";
import { Eyebrow, StatusBadge } from "../EnergixBrand";
import { useVirtualMeter } from "../../context/VirtualMeterContext";
import type { VirtualMeterAiAnalysis } from "../../types/virtualMeter";

export type SequentialStepStatus = "waiting" | "running" | "completed" | "failed";

export interface LiveSequentialSteps {
  forecasting: { status: SequentialStepStatus; error: string | null };
  nilm: { status: SequentialStepStatus; error: string | null };
  anomaly: { status: SequentialStepStatus; error: string | null };
}

function StepRow({
  index,
  title,
  status,
  error,
}: {
  index: string;
  title: string;
  status: SequentialStepStatus;
  error: string | null;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-hairline bg-background/50 px-4 py-3 text-xs">
      <div className="flex items-center gap-3">
        <span className="font-mono text-[11px] text-muted-foreground">{index}.</span>
        <span className="font-medium tracking-tight text-foreground">{title}</span>
      </div>
      <div className="flex items-center gap-2 font-mono text-[11px]">
        {status === "waiting" && <span className="text-muted-foreground">Waiting...</span>}
        {status === "running" && (
          <span className="inline-flex items-center gap-1.5 text-glow">
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> Running...
          </span>
        )}
        {status === "completed" && (
          <span className="inline-flex items-center gap-1 text-glow">
            <CheckCircle2 className="size-3.5" aria-hidden="true" /> Completed ✓
          </span>
        )}
        {status === "failed" && (
          <span className="inline-flex items-center gap-1 text-destructive">
            <AlertTriangle className="size-3.5" aria-hidden="true" /> Failed{error ? `: ${error}` : ""}
          </span>
        )}
      </div>
    </div>
  );
}

export function LiveSmartMeterPanel({
  steps,
  running,
  error,
  result,
  onRunAnalysis,
}: {
  steps: LiveSequentialSteps;
  running: boolean;
  error: string | null;
  result: VirtualMeterAiAnalysis | null;
  onRunAnalysis: () => void;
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

  const latestTimestamp = transmissionLogs[0]?.timestamp ?? new Date().toISOString();
  const hasReadings = appliances.some((a) => a.status === "ON") || transmissionLogs.length > 0;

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

  return (
    <div className="space-y-6">
      <section className="glass-panel rounded-3xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Eyebrow>Source: Virtual Smart Meter · {meterId}</Eyebrow>
              <StatusBadge tone={connTone} label={`WebSocket: ${connLabel}`} />
            </div>
            <h2 className="mt-1.5 text-lg font-medium tracking-tight text-foreground">
              Live Smart Meter Stream
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Reads live appliance telemetry over <code className="font-mono">/api/v1/virtual-meter/ws</code> with <code className="font-mono">I = P / V</code>.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {runState !== "running" && (
              <button
                type="button"
                onClick={startSimulation}
                className="glass-pill inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-xs text-foreground hover:border-glow/40"
              >
                <Radio className="size-3.5 text-glow" /> Connect &amp; Stream
              </button>
            )}
            <button
              type="button"
              onClick={onRunAnalysis}
              disabled={running}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-glow px-5 text-xs font-semibold text-black hover:opacity-95 disabled:opacity-40"
            >
              {running ? (
                <>
                  <RefreshCw className="size-3.5 animate-spin" /> Running Sequential AI…
                </>
              ) : (
                <>
                  <Play className="size-3.5" /> RUN AI ANALYSIS
                </>
              )}
            </button>
          </div>
        </div>

        {/* Summary Metrics */}
        <div className="grid gap-4 sm:grid-cols-4 border-y border-hairline py-4">
          <div>
            <Eyebrow>Total Power</Eyebrow>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-foreground">{totalPowerW} W</p>
          </div>
          <div>
            <Eyebrow>Total Current (I = P / V)</Eyebrow>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-foreground">{current.toFixed(2)} A</p>
          </div>
          <div>
            <Eyebrow>Voltage</Eyebrow>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-foreground">{voltage.toFixed(1)} V</p>
          </div>
          <div>
            <Eyebrow>Active Appliances</Eyebrow>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-foreground">
              {activeCount} / {appliances.length}
            </p>
          </div>
        </div>

        {/* Live Incoming Appliance Data Table */}
        {hasReadings ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                  <th className="py-2 pr-3">Appliance</th>
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3 text-right">Power (W)</th>
                  <th className="py-2 pr-3 text-right">Current (A)</th>
                  <th className="py-2 pr-3 text-right">Voltage (V)</th>
                  <th className="py-2 text-right">Timestamp</th>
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
                      <td className="py-2 text-right font-mono text-muted-foreground">{latestTimestamp.slice(11, 19)} UTC</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="rounded-2xl border border-dashed border-hairline p-6 text-center text-xs text-muted-foreground">
            No live smart meter readings received yet. Start streaming in Virtual Smart Meter or click Connect &amp; Stream.
          </div>
        )}
      </section>

      {/* Sequential Execution Sequence: MODEL 1 -> MODEL 2 -> MODEL 3 */}
      <section className="glass-panel rounded-3xl p-6 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Activity className="size-4 text-glow" />
            <h3 className="text-sm font-medium text-foreground">Sequential AI Pipeline (Model 1 → Model 2 → Model 3)</h3>
          </div>
          <Eyebrow>Virtual Smart Meter Source</Eyebrow>
        </div>
        <StepRow index="01" title="ENERGY FORECASTING" status={steps.forecasting.status} error={steps.forecasting.error} />
        <StepRow index="02" title="NILM APPLIANCE DETECTION" status={steps.nilm.status} error={steps.nilm.error} />
        <StepRow index="03" title="ANOMALY DETECTION" status={steps.anomaly.status} error={steps.anomaly.error} />

        {error && (
          <div role="alert" className="flex items-center justify-between gap-3 rounded-2xl border border-destructive/40 bg-destructive/15 px-4 py-3 text-xs text-destructive">
            <span>{error}</span>
            <button
              type="button"
              onClick={onRunAnalysis}
              className="rounded-full border border-destructive/40 bg-background px-3 py-1 text-foreground hover:border-glow/40"
            >
              Retry
            </button>
          </div>
        )}
      </section>

      {/* Unified Results on Same Page */}
      {result && (
        <section className="grid gap-5 lg:grid-cols-3">
          <div className="glass-panel rounded-3xl p-5 space-y-2">
            <Eyebrow>01 · Energy Forecasting (XGBoost)</Eyebrow>
            <p className="text-xs text-muted-foreground">Model: {result.forecasting.model_name}</p>
            <div className="grid grid-cols-2 gap-2 pt-2 text-xs">
              <div>
                <span className="text-muted-foreground">Current Load</span>
                <p className="font-mono text-base font-semibold">{result.forecasting.current_power_kw.toFixed(3)} kW</p>
              </div>
              <div>
                <span className="text-muted-foreground">Next Hour</span>
                <p className="font-mono text-base font-semibold text-glow">{result.forecasting.predicted_next_hour_kwh.toFixed(3)} kWh</p>
              </div>
              <div>
                <span className="text-muted-foreground">24h Total</span>
                <p className="font-mono text-base font-semibold">{result.forecasting.predicted_24h_total_kwh.toFixed(2)} kWh</p>
              </div>
              <div>
                <span className="text-muted-foreground">Trend</span>
                <p className="font-mono text-base font-semibold uppercase">{result.forecasting.trend}</p>
              </div>
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5 space-y-2">
            <Eyebrow>02 · NILM Appliance Detection</Eyebrow>
            <p className="text-[11px] text-muted-foreground">
              Analyzed aggregate power only (zero simulator label leakage).
            </p>
            <div className="space-y-2 pt-1">
              {result.nilm.comparison.map((c) => (
                <div key={c.circuit_code} className="rounded-xl border border-hairline px-3 py-2 text-xs">
                  <div className="flex justify-between font-medium">
                    <span>{c.display_name}</span>
                    <span className="font-mono text-[10px] text-glow">{c.ai_predicted_state}</span>
                  </div>
                  <div className="mt-1 flex justify-between font-mono text-[11px] text-muted-foreground">
                    <span>AI Est: {c.ai_predicted_power_w} W</span>
                    <span>Sim Truth: {c.simulator_actual_power_w} W</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5 space-y-2">
            <Eyebrow>03 · Anomaly Detection</Eyebrow>
            <p className="text-base font-semibold text-foreground">
              {result.anomaly_detection.anomaly_detected ? "Anomalous Readings Detected" : "Normal Consumption"}
            </p>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <span className="text-muted-foreground">Anomaly Score</span>
                <p className="font-mono text-base font-semibold">{result.anomaly_detection.anomaly_score.toFixed(4)}</p>
              </div>
              <div>
                <span className="text-muted-foreground">Timestamp</span>
                <p className="font-mono text-xs">{result.anomaly_detection.timestamp.slice(11, 19)} UTC</p>
              </div>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">{result.anomaly_detection.possible_cause}</p>
          </div>
        </section>
      )}
    </div>
  );
}
