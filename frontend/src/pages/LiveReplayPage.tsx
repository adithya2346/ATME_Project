import { useEffect, useState } from "react";
import { Pause, Play, RotateCcw, SkipForward, SquareActivity } from "lucide-react";
import { api } from "../lib/api";
import { KpiCard, PageHeader } from "../components/ui/Primitives";

export default function LiveReplayPage() {
  const [liveStatus, setLiveStatus] = useState<Record<string, unknown> | null>(null);
  const [replayStatus, setReplayStatus] = useState<Record<string, unknown> | null>(null);
  const [rolling, setRolling] = useState<Record<string, unknown> | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [hoursStep, setHoursStep] = useState(24);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const refresh = async () => {
    setErr(null);
    try {
      const [ls, rs, rm] = await Promise.all([
        api.realtimeStatus("live"),
        api.replayStatus(),
        api.realtimeRollingMetrics("replay").catch(() => null),
      ]);
      setLiveStatus(ls);
      setReplayStatus(rs);
      setRolling(rm);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const triggerReplay = async (action: "start" | "pause" | "resume" | "step" | "reset") => {
    setErr(null);
    setMsg(null);
    try {
      const payload =
        action === "start"
          ? { speed: 12.0 }
          : action === "step"
          ? { hours: hoursStep }
          : undefined;
      const res = await api.replayControl(action, apiKey.trim(), payload);
      setReplayStatus(res);
      setMsg(`Replay action '${action}' executed (${String(res.playback_state)}).`);
      const rm = await api.realtimeRollingMetrics("replay").catch(() => null);
      if (rm) setRolling(rm);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="OPERATIONS & SIMULATION"
        title="Live Telemetry & Simulation Replay"
        subtitle="Monitor live ingestion freshness or step through December 2017 BDG2 replay isolated from live meters."
      />

      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-xl border px-4 py-3 text-xs ${err ? "border-amber/40 bg-amber/10 text-amber" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Live Mode Freshness" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <SquareActivity className="size-4 text-glow" aria-hidden="true" />
              <h2 className="text-base font-semibold">Live Mode Freshness &amp; Telemetry</h2>
            </div>
            <span className="rounded-full border border-hairline px-2.5 py-0.5 text-[11px] uppercase text-muted-foreground">LIVE OPERATIONS</span>
          </div>
          {liveStatus ? (
            <div className="space-y-3">
              <div className="grid gap-2.5 sm:grid-cols-2">
                <KpiCard label="Mode Status" value={String(liveStatus.status ?? liveStatus.mode ?? "idle")} tone="glow" />
                <KpiCard
                  label="Latest Observation (UTC)"
                  value={String(liveStatus.latest_reading_utc ?? liveStatus.data_as_of_utc ?? "None")}
                />
              </div>
              <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
                <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
                  Developer View — Live Status JSON
                </summary>
                <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-muted-foreground">
                  {JSON.stringify(liveStatus, null, 2)}
                </pre>
              </details>
            </div>
          ) : (
            <p role="status" className="text-xs text-muted-foreground">Loading live status…</p>
          )}
        </section>

        <section aria-label="Simulation Replay Controller" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Simulation Replay Controller (December 2017 BDG2)</h2>
              <p className="text-xs text-muted-foreground">Replays isolated historical streams without contaminating production live telemetry.</p>
            </div>
            <span className="rounded-full border border-amber/40 bg-amber/10 px-2.5 py-0.5 text-[11px] uppercase text-amber">SIMULATION REPLAY</span>
          </div>

          <div className="grid gap-2 sm:grid-cols-2 text-xs">
            <label className="space-y-1">
              <span className="text-muted-foreground">Server / Replay X-API-Key (if configured)</span>
              <input
                type="password"
                placeholder="ENERGIX_API_KEY"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Step Increment (hours)</span>
              <input
                type="number"
                min="1"
                max="168"
                value={hoursStep}
                onChange={(e) => setHoursStep(Number(e.target.value))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
          </div>

          <div className="flex flex-wrap gap-2 text-xs">
            <button type="button" onClick={() => void triggerReplay("start")} className="min-h-[36px] inline-flex items-center gap-1 rounded-xl bg-glow px-3 py-2 font-semibold text-black">
              <Play className="size-3.5" aria-hidden="true" /> Start Replay
            </button>
            <button type="button" onClick={() => void triggerReplay("pause")} className="min-h-[36px] inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <Pause className="size-3.5" aria-hidden="true" /> Pause
            </button>
            <button type="button" onClick={() => void triggerReplay("step")} className="min-h-[36px] inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <SkipForward className="size-3.5" aria-hidden="true" /> Step +{hoursStep}h
            </button>
            <button type="button" onClick={() => void triggerReplay("reset")} className="min-h-[36px] inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <RotateCcw className="size-3.5" aria-hidden="true" /> Reset Replay
            </button>
          </div>

          {replayStatus && (
            <div className="rounded-xl border border-hairline bg-surface/70 p-3 text-xs space-y-1">
              <div>
                State: <strong>{String(replayStatus.playback_state)}</strong> · Clock:{" "}
                <span className="font-mono">{String(replayStatus.simulated_time_utc)}</span>
              </div>
              <div className="text-muted-foreground">
                Progress: {String(replayStatus.hours_replayed)} / {String(replayStatus.total_hours)} hours
              </div>
            </div>
          )}
        </section>
      </div>

      {rolling && (
        <section aria-label="Rolling Replay Accuracy" className="glass-panel rounded-2xl p-5 space-y-4">
          <h2 className="text-sm font-semibold">Rolling Replay Accuracy (Matched Observations Only)</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard label="Matched Points" value={String(rolling.matched_points ?? "—")} />
            <KpiCard
              label="Primary MAPE"
              value={rolling.lightgbm_mape !== undefined ? `${Number(rolling.lightgbm_mape).toFixed(2)}%` : "—"}
              tone="glow"
            />
            <KpiCard
              label="Baseline MAPE"
              value={rolling.baseline_mape !== undefined ? `${Number(rolling.baseline_mape).toFixed(2)}%` : "—"}
            />
            <KpiCard
              label="Evaluation Mode"
              value={String(rolling.mode ?? "replay")}
              tone="forecast"
            />
          </div>
          <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
            <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
              Developer View — Raw Rolling Metrics JSON
            </summary>
            <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-muted-foreground">
              {JSON.stringify(rolling, null, 2)}
            </pre>
          </details>
        </section>
      )}
    </div>
  );
}
