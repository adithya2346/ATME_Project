import { useEffect } from "react";
import { Play, Radio, Square } from "lucide-react";
import { DeviceGrid } from "../features/myAppliances/components/DeviceControls";
import { Eyebrow, StatusBadge } from "../components/EnergixBrand";
import { useVirtualMeter } from "../context/VirtualMeterContext";

export default function VirtualSmartMeterPage({
  onManage,
}: {
  onManage?: () => void;
}) {
  const {
    meterId,
    runState,
    appliances,
    totalPowerW,
    activeCount,
    connectionStatus,
    transmissionIntervalSec,
    transmissionLogs,
    setTransmissionIntervalSec,

    startSimulation,
    stopSimulation,
    ensureStarted,
  } = useVirtualMeter();

  useEffect(() => {
    ensureStarted();
  }, [ensureStarted]);

  const isRunning = runState === "running";
  const lastTx = transmissionLogs[0];
  const connectionLabel =
    connectionStatus === "connected"
      ? "Connected"
      : connectionStatus === "connecting"
        ? "Connecting..."
        : connectionStatus === "error"
          ? "Connection Error"
          : "Disconnected";

  const connectionTone =
    connectionStatus === "connected"
      ? "glow"
      : connectionStatus === "error"
        ? "danger"
        : "signal";

  return (
    <div className="page-enter space-y-6">
      {/* HEADER: Virtual Smart Meter | Connected / Disconnected */}
      <header className="glass-panel rounded-3xl p-6 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <Eyebrow>{meterId} · Smart Electricity Meter</Eyebrow>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-medium tracking-tight text-foreground">
              Virtual Smart Meter
            </h1>
            <StatusBadge
              tone={connectionTone}
              label={`WebSocket: ${connectionLabel}`}
            />
          </div>
        </div>

        <div className="flex items-center gap-6">
          <div className="text-right">
            <Eyebrow>Total Load</Eyebrow>
            <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
              {totalPowerW.toLocaleString()} W
            </p>
          </div>
          <div className="border-l border-hairline pl-6 text-right">
            <Eyebrow>Active Appliances</Eyebrow>
            <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
              {activeCount} / {appliances.length}
            </p>
          </div>
        </div>
      </header>

      {/* BODY: Household Appliance Cards with ON/OFF Switches */}
      <section aria-label="Household Appliances">
        {!appliances.some((a) => a.nominalPowerW > 0) && (
          <div className="device-empty">
            <h2>Set up your virtual load</h2>
            <p>Add an appliance with a power rating to start readings.</p>
          </div>
        )}
        <DeviceGrid />
        {onManage && (
          <button className="action" onClick={onManage}>
            Manage appliances
          </button>
        )}
      </section>

      {/* FOOTER: Start Simulation | Stop Simulation + Transmission Status */}
      <footer className="glass-panel rounded-3xl px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={startSimulation}
            disabled={isRunning}
            className="inline-flex h-10 items-center gap-2 rounded-full bg-glow px-5 text-xs font-semibold text-black transition hover:opacity-95 disabled:opacity-40"
          >
            <Play className="size-3.5" /> Start Simulation
          </button>
          <button
            type="button"
            onClick={stopSimulation}
            disabled={!isRunning}
            className="glass-pill inline-flex h-10 items-center gap-2 rounded-full px-5 text-xs font-medium text-foreground transition hover:border-destructive/50 disabled:opacity-40"
          >
            <Square className="size-3.5" /> Stop Simulation
          </button>
          <label className="ml-2 flex items-center gap-2 text-xs text-muted-foreground">
            <span>Interval</span>
            <select
              aria-label="Transmission interval"
              value={transmissionIntervalSec}
              onChange={(e) =>
                setTransmissionIntervalSec(Number(e.target.value))
              }
              className="rounded-full border border-hairline bg-background px-3 py-1.5 font-mono text-xs text-foreground"
            >
              <option value={1}>1s</option>
              <option value={2}>2s</option>
              <option value={5}>5s</option>
            </select>
          </label>
        </div>

        <div className="flex items-center gap-2 font-mono text-xs text-muted-foreground">
          <Radio
            className={`size-3.5 ${isRunning ? "text-glow animate-pulse" : "text-muted-foreground"}`}
          />
          <span>
            {!appliances.some((a) => a.nominalPowerW > 0)
              ? "Waiting for appliance setup"
              : isRunning
                ? `Transmitting readings every ${transmissionIntervalSec}s${lastTx ? ` · Last: ${lastTx.timestamp.slice(11, 19)} UTC (${lastTx.totalPowerW} W)` : ""}`
                : "Simulation stopped · Readings not being transmitted"}
          </span>
        </div>
      </footer>
    </div>
  );
}
