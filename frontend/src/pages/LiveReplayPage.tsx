import { useEffect, useState } from "react";
import { Pause, Play, RotateCcw, SkipForward, SquareActivity } from "lucide-react";
import { api } from "../lib/api";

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
      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-2xl border px-4 py-3 text-xs ${err ? "border-amber/40 bg-amber/10 text-amber" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-3xl p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <SquareActivity className="size-4 text-glow" />
              <h2 className="text-base font-semibold">Live Mode Freshness & Telemetry</h2>
            </div>
            <span className="rounded-full border border-hairline px-2.5 py-0.5 text-[11px] uppercase text-muted-foreground">LIVE OPERATIONS</span>
          </div>
          {liveStatus ? (
            <pre className="max-h-60 overflow-auto rounded-2xl border border-hairline bg-background p-3 font-mono text-[11px] text-muted-foreground">
              {JSON.stringify(liveStatus, null, 2)}
            </pre>
          ) : (
            <p className="text-xs text-muted-foreground">Loading live status…</p>
          )}
        </div>

        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Simulation Replay Controller (December 2017 BDG2)</h2>
              <p className="text-xs text-muted-foreground">Replays isolated historical streams without contaminating production live telemetry.</p>
            </div>
            <span className="rounded-full border border-amber/40 bg-amber/10 px-2.5 py-0.5 text-[11px] uppercase text-amber">SIMULATION REPLAY</span>
          </div>

          <div className="grid gap-2 sm:grid-cols-2 text-xs">
            <label className="space-y-1">
              <span>Server / Replay X-API-Key (if configured)</span>
              <input
                type="password"
                placeholder="ENERGIX_API_KEY"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span>Step Increment (hours)</span>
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
            <button type="button" onClick={() => triggerReplay("start")} className="inline-flex items-center gap-1 rounded-xl bg-glow px-3 py-2 font-semibold text-black">
              <Play className="size-3.5" /> Start Replay
            </button>
            <button type="button" onClick={() => triggerReplay("pause")} className="inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <Pause className="size-3.5" /> Pause
            </button>
            <button type="button" onClick={() => triggerReplay("step")} className="inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <SkipForward className="size-3.5" /> Step +{hoursStep}h
            </button>
            <button type="button" onClick={() => triggerReplay("reset")} className="inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-2">
              <RotateCcw className="size-3.5" /> Reset Replay
            </button>
          </div>

          {replayStatus && (
            <div className="rounded-2xl border border-hairline bg-card/70 p-3 text-xs space-y-1">
              <div>
                State: <strong>{String(replayStatus.playback_state)}</strong> · Clock: <span className="font-mono">{String(replayStatus.simulated_time_utc)}</span>
              </div>
              <div className="text-muted-foreground">
                Progress: {String(replayStatus.hours_replayed)} / {String(replayStatus.total_hours)} hours
              </div>
            </div>
          )}
        </div>
      </div>

      {rolling && (
        <div className="glass-panel rounded-3xl p-5 space-y-2">
          <h3 className="text-sm font-semibold">Rolling Replay Accuracy (Matched Observations Only)</h3>
          <pre className="max-h-56 overflow-auto rounded-2xl border border-hairline bg-background p-3 font-mono text-[11px] text-muted-foreground">
            {JSON.stringify(rolling, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
