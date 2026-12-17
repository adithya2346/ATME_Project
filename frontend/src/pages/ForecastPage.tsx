import { useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Sparkles } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building, api } from "../lib/api";
import { isAbortError } from "../lib/apiCore";
import { ChartPoint, RechartsEnergyChart } from "../components/RechartsEnergyChart";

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
      <div className="glass-panel rounded-3xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-foreground">24-Hour Day-Ahead Forecasting</h2>
            <p className="text-xs text-muted-foreground">
              Select mode and model family (`auto` uses promoted personalized model if active, otherwise Global LightGBM; `xgboost` selects Global XGBoost).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Forecast data mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "live" | "historical" | "replay")}
              className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
            >
              <option value="live">Operational / Live</option>
              <option value="historical">Historical Archive</option>
              <option value="replay">Simulation Replay</option>
            </select>
            <select
              aria-label="Forecast model family"
              value={modelFamily}
              onChange={(e) => setModelFamily(e.target.value as "auto" | "lightgbm" | "xgboost")}
              className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
            >
              <option value="auto">Auto (Personalized / Global LightGBM)</option>
              <option value="lightgbm">Universal LightGBM</option>
              <option value="xgboost">Universal XGBoost</option>
            </select>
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
              className="rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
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
          <div className="rounded-2xl border border-hairline bg-card/70 p-3 text-xs space-y-1">
            <div>
              Model used: <span className="font-mono text-glow">{forecast.model_id}</span> · Origin: {forecast.forecast_origin_utc} · Version #{forecast.version}
            </div>
            {forecast.routing_reason && <div className="text-muted-foreground">Routing note: {forecast.routing_reason}</div>}
          </div>
        )}

        {chartData.length ? (
          <RechartsEnergyChart data={chartData} height={270} />
        ) : (
          <p className="text-xs text-muted-foreground">No readings or forecast points available in this view yet.</p>
        )}
      </div>

      <div className="glass-panel rounded-3xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-foreground">Personalization & Ridge Calibration Validation Gate</h3>
            <p className="text-xs text-muted-foreground">
              Requires &gt;= 720 continuous hourly intervals. Promoted ONLY if local LightGBM, Global Blend, or Ridge Calibration strictly reduces MAE on untouched chronological holdout.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!selectedBuilding || busy}
              onClick={triggerPersonalization}
              className="inline-flex items-center gap-1.5 rounded-xl border border-glow/40 bg-glow/10 px-3.5 py-2 text-xs font-medium text-glow hover:bg-glow/20 disabled:opacity-40"
            >
              <Sparkles className="size-3.5" /> Train & Evaluate Personalized
            </button>
            <button
              type="button"
              disabled={!selectedBuilding || busy}
              onClick={handleRollback}
              className="inline-flex items-center gap-1.5 rounded-xl border border-hairline px-3 py-2 text-xs text-foreground hover:bg-card disabled:opacity-40"
            >
              <RotateCcw className="size-3.5" /> Rollback
            </button>
            {pollingJob && (
              <button
                type="button"
                onClick={stopPolling}
                className="inline-flex items-center gap-1.5 rounded-xl border border-hairline px-3 py-2 text-xs text-muted-foreground hover:text-foreground"
              >
                Stop Waiting (Server Continues)
              </button>
            )}
          </div>
        </div>

        {jobState && <p className="text-xs text-glow">{jobState}</p>}
        {elig && (
          <p className="text-xs text-muted-foreground">
            Eligibility: <span className="font-semibold text-foreground">{String(elig.level_name)}</span> ({String(elig.valid_history_hours)}h valid) — {String(elig.message)}
          </p>
        )}

        {reg && (
          <div className="grid gap-3 md:grid-cols-4 text-xs">
            <div className="rounded-xl border border-hairline p-3">
              <div className="text-muted-foreground">Status</div>
              <div className="mt-1 font-semibold text-foreground">{String(reg.lifecycle_status)}</div>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <div className="text-muted-foreground">Selected Strategy</div>
              <div className="mt-1 font-mono text-foreground">{String(reg.strategy)}</div>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <div className="text-muted-foreground">MAE vs Global</div>
              <div className="mt-1 font-semibold text-glow">{String(reg.mae_improvement_pct)}%</div>
            </div>
            <div className="rounded-xl border border-hairline p-3">
              <div className="text-muted-foreground">Holdout Rows</div>
              <div className="mt-1 font-semibold text-foreground">{String(reg.holdout_rows)}</div>
            </div>
          </div>
        )}

        {candidates && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-muted-foreground">
                  <th className="py-2 pr-3">Candidate</th>
                  <th className="py-2 pr-3">MAE (kWh)</th>
                  <th className="py-2 pr-3">RMSE (kWh)</th>
                  <th className="py-2 pr-3">WAPE (%)</th>
                  <th className="py-2">MASE</th>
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
      </div>
    </div>
  );
}
