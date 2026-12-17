import { useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Sparkles } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building, api } from "../lib/api";
import { isAbortError } from "../lib/apiCore";
import { formatTimestampWithZone } from "../lib/format";
import { ChartPoint, RechartsEnergyChart } from "../components/RechartsEnergyChart";
import { EmptyState, PageHeader } from "../components/ui/Primitives";

export interface ForecastPageProps {
  token: string;
  selectedBuilding: V1Building | undefined;
  readings: ReadingPoint[];
  forecast: ForecastResponse | null;
  forecastMsg: string | null;
  personalization: Record<string, unknown> | null;
  onRefreshBuilding: () => Promise<void>;
  onGenerateForecast: (options: { mode: "live" | "historical" | "replay"; model_family: "auto" | "lightgbm" | "xgboost" }) => Promise<void>;
}

export default function ForecastPage({
  token,
  selectedBuilding,
  readings,
  forecast,
  forecastMsg,
  personalization,
  onRefreshBuilding,
  onGenerateForecast,
}: ForecastPageProps) {
  const [mode, setMode] = useState<"live" | "historical" | "replay">("live");
  const [modelFamily, setModelFamily] = useState<"auto" | "lightgbm" | "xgboost">("auto");
  const [busy, setBusy] = useState(false);
  const [pollingJob, setPollingJob] = useState(false);
  const [jobState, setJobState] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const pollAbortRef = useRef<AbortController | null>(null);
  const pollCancelledRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      pollCancelledRef.current = true;
      pollAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    pollCancelledRef.current = true;
    pollAbortRef.current?.abort();
    setPollingJob(false);
  }, [selectedBuilding?.building_id]);

  const chartData: ChartPoint[] = useMemo(() => {
    const histPts: ChartPoint[] = readings.slice(-48).map((r) => ({
      t: r.timestamp_utc,
      actual: Number(r.energy_kwh.toFixed(2)),
      forecast: null,
    }));
    const fcPts: ChartPoint[] = (forecast?.points ?? []).map((p) => ({
      t: p.timestamp_utc,
      actual: null,
      forecast: Number(p.predicted_kwh.toFixed(2)),
    }));
    return [...histPts, ...fcPts];
  }, [readings, forecast]);

  const reg = (personalization?.personalized_registry as Record<string, unknown> | null) ?? null;
  const elig = (personalization?.eligibility as Record<string, unknown> | null) ?? null;
  const candidates = (reg?.candidate_metrics as Record<string, Record<string, unknown>> | undefined) ?? null;

  const stopPolling = () => {
    pollCancelledRef.current = true;
    pollAbortRef.current?.abort();
    setPollingJob(false);
    setBusy(false);
    setJobState("Stopped client polling view; backend training may continue on the server.");
  };

  const triggerPersonalization = async () => {
    if (!selectedBuilding) return;
    pollAbortRef.current?.abort();
    const ac = new AbortController();
    pollAbortRef.current = ac;
    pollCancelledRef.current = false;
    setBusy(true);
    setPollingJob(true);
    setErr(null);
    setJobState("Queuing chronological holdout training (LightGBM vs Blend vs Ridge calibration)…");
    try {
      const res = await api.trainPersonalized(token, selectedBuilding.building_id);
      const jobId = res.job_id;
      for (let i = 0; i < 25; i++) {
        await new Promise((r) => setTimeout(r, 1200));
        if (!mountedRef.current || pollCancelledRef.current || ac.signal.aborted) return;
        const j = await api.getJob(token, jobId, ac.signal);
        if (!mountedRef.current || pollCancelledRef.current || ac.signal.aborted) return;
        const st = String(j.status || "running");
        setJobState(`Job ${jobId}: ${st}`);
        if (st === "completed" || st === "failed" || st === "interrupted") {
          break;
        }
      }
      if (mountedRef.current && !pollCancelledRef.current) {
        await onRefreshBuilding();
      }
    } catch (e) {
      if (!mountedRef.current || isAbortError(e)) return;
      setErr((e as Error).message);
    } finally {
      if (mountedRef.current) {
        setPollingJob(false);
        setBusy(false);
      }
    }
  };

  const handleRollback = async () => {
    if (!selectedBuilding) return;
    setBusy(true);
    setErr(null);
    try {
      await api.rollbackPersonalized(token, selectedBuilding.building_id);
      setJobState("Rolled back active model to prior validated artifact or Global Universal fallback.");
      await onRefreshBuilding();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={selectedBuilding ? `${selectedBuilding.display_name} · ${selectedBuilding.timezone}` : "SELECT A FACILITY"}
        title="24-Hour Day-Ahead Forecasting"
        subtitle="Auto selects a promoted personalized model if active, otherwise Global LightGBM; XGBoost uses Global Universal XGBoost."
      />

      <div className="glass-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-muted-foreground">Data mode</span>
              <select
                aria-label="Forecast data mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as "live" | "historical" | "replay")}
                className="min-h-[38px] block rounded-xl border border-hairline bg-background px-3 py-2 text-xs text-foreground"
              >
                <option value="live">Operational / Live</option>
                <option value="historical">Historical Archive</option>
                <option value="replay">Simulation Replay</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Model family</span>
              <select
                aria-label="Forecast model family"
                value={modelFamily}
                onChange={(e) => setModelFamily(e.target.value as "auto" | "lightgbm" | "xgboost")}
                className="min-h-[38px] block rounded-xl border border-hairline bg-background px-3 py-2 text-xs text-foreground"
              >
                <option value="auto">Auto (Personalized / Global LightGBM)</option>
                <option value="lightgbm">Universal LightGBM</option>
                <option value="xgboost">Universal XGBoost</option>
              </select>
            </label>
            <button
              type="button"
              disabled={!selectedBuilding || busy}
              onClick={async () => {
                setBusy(true);
                setErr(null);
                try {
                  await onGenerateForecast({ mode, model_family: modelFamily });
                } catch (e) {
                  setErr((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
              className="min-h-[38px] rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {busy ? "Forecasting…" : "Run 24h Forecast"}
            </button>
          </div>
        </div>

        {(forecastMsg || err) && (
          <p role="alert" className="rounded-xl border border-amber/30 bg-amber/10 px-3 py-2 text-xs text-amber">
            {err || forecastMsg}
          </p>
        )}

        {forecast && (
          <div className="rounded-xl border border-hairline bg-surface/70 p-3 text-xs space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span>
                Model used: <span className="font-mono text-glow">{forecast.model_id}</span> · Origin:{" "}
                {formatTimestampWithZone(forecast.forecast_origin_utc, selectedBuilding?.timezone)} · Version #{forecast.version}
              </span>
              {forecast.confidence_level === "low_confidence" && (
                <span className="rounded-full border border-amber/40 bg-amber/10 px-2 py-0.5 text-[11px] font-medium text-amber">
                  Low confidence (&lt;24h history)
                </span>
              )}
              {(forecast.model_scope_label || !selectedBuilding?.model_applicable) && (
                <span className="rounded-full border border-hairline bg-background px-2 py-0.5 text-[11px] text-amber">
                  Universal model, not building-specific
                </span>
              )}
              {forecast.method_used && (
                <span className="rounded-full border border-hairline bg-background px-2 py-0.5 font-mono text-[11px] text-muted-foreground">
                  {forecast.method_used}
                </span>
              )}
            </div>
            {forecast.routing_reason && <div className="text-muted-foreground">Routing note: {forecast.routing_reason}</div>}
          </div>
        )}

        {chartData.length ? (
          <RechartsEnergyChart
            data={chartData}
            height={270}
            title="Day-Ahead Forecast Curve"
            downloadFilename={`${selectedBuilding?.building_id || "building"}-forecast.csv`}
          />
        ) : (
          <EmptyState
            title="No forecast or historical readings yet"
            description="Ingest at least 24 hours of readings under Buildings & Import, then run a day-ahead forecast."
          />
        )}
      </div>

      <section aria-label="Personalization and Ridge Calibration" className="glass-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-foreground">Personalization &amp; Ridge Calibration Validation Gate</h2>
            <p className="text-xs text-muted-foreground">
              Requires &ge; 720 continuous hourly intervals. Promoted ONLY if local LightGBM, Global Blend, or Ridge Calibration strictly reduces MAE on untouched chronological holdout.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!selectedBuilding || busy}
              onClick={() => void triggerPersonalization()}
              className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl border border-glow/40 bg-glow/10 px-3.5 py-2 text-xs font-medium text-glow hover:bg-glow/20 disabled:opacity-40"
            >
              <Sparkles className="size-3.5" aria-hidden="true" /> Train &amp; Evaluate Personalized
            </button>
            <button
              type="button"
              disabled={!selectedBuilding || busy}
              onClick={() => void handleRollback()}
              className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl border border-hairline px-3 py-2 text-xs text-foreground hover:bg-surface disabled:opacity-40"
            >
              <RotateCcw className="size-3.5" aria-hidden="true" /> Rollback
            </button>
            {pollingJob && (
              <button
                type="button"
                onClick={stopPolling}
                className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl border border-hairline px-3 py-2 text-xs text-muted-foreground hover:text-foreground"
              >
                Stop Waiting (Server Continues)
              </button>
            )}
          </div>
        </div>

        {jobState && <p role="status" className="text-xs text-glow">{jobState}</p>}
        {elig && (
          <p className="text-xs text-muted-foreground">
            Eligibility: <span className="font-semibold text-foreground">{String(elig.level_name)}</span> ({String(elig.valid_history_hours)}h valid) — {String(elig.message)}
          </p>
        )}

        {reg && (
          <dl className="grid gap-3 md:grid-cols-4 text-xs">
            <div className="rounded-xl border border-hairline p-3">
              <dt className="text-muted-foreground">Status</dt>
              <dd className="mt-1 font-semibold text-foreground">{String(reg.lifecycle_status)}</dd>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <dt className="text-muted-foreground">Selected Strategy</dt>
              <dd className="mt-1 font-mono text-foreground">{String(reg.strategy)}</dd>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <dt className="text-muted-foreground">MAE vs Global</dt>
              <dd className="mt-1 font-semibold text-glow">{String(reg.mae_improvement_pct)}%</dd>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <dt className="text-muted-foreground">Holdout Rows</dt>
              <dd className="mt-1 font-semibold text-foreground">{String(reg.holdout_rows)}</dd>
            </div>
          </dl>
        )}

        {candidates && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-muted-foreground">
                  <th scope="col" className="py-2 pr-3">Candidate</th>
                  <th scope="col" className="py-2 pr-3">MAE (kWh)</th>
                  <th scope="col" className="py-2 pr-3">RMSE (kWh)</th>
                  <th scope="col" className="py-2 pr-3">WAPE (%)</th>
                  <th scope="col" className="py-2">MASE</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(candidates).map(([k, v]) => (
                  <tr key={k} className="border-b border-hairline/40">
                    <td className="py-2 pr-3 font-mono">{k}</td>
                    <td className="py-2 pr-3">{String(v.mae ?? "-")}</td>
                    <td className="py-2 pr-3">{String(v.rmse ?? "-")}</td>
                    <td className="py-2 pr-3">{String(v.wape ?? "-")}</td>
                    <td className="py-2">{String(v.mase ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
