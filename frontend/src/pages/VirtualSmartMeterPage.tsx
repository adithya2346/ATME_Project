import { useEffect } from "react";
import {
  Cpu,
  Droplets,
  Fan,
  Flame,
  Laptop,
  Lightbulb,
  Microwave,
  Monitor,
  Play,
  Power,
  Radio,
  Snowflake,
  Square,
  Tv,
  Utensils,
  Waves,
  Zap,
} from "lucide-react";
import { Eyebrow, StatusBadge } from "../components/EnergixBrand";
import { useVirtualMeter } from "../context/VirtualMeterContext";

function ApplianceIcon({ iconKey, active }: { iconKey: string; active: boolean }) {
  const cls = `size-4 shrink-0 ${active ? "text-glow" : "text-muted-foreground"}`;
  switch (iconKey) {
    case "ac":
      return <Snowflake className={cls} />;
    case "fridge":
      return <Cpu className={cls} />;
    case "fan":
      return <Fan className={cls} />;
    case "tv":
      return <Tv className={cls} />;
    case "washer":
      return <Waves className={cls} />;
    case "microwave":
      return <Microwave className={cls} />;
    case "heater":
      return <Flame className={cls} />;
    case "light":
      return <Lightbulb className={cls} />;
    case "desktop":
      return <Monitor className={cls} />;
    case "laptop":
      return <Laptop className={cls} />;
    case "iron":
      return <Zap className={cls} />;
    case "pump":
      return <Droplets className={cls} />;
    case "oven":
      return <Flame className={cls} />;
    case "dishwasher":
      return <Utensils className={cls} />;
    default:
      return <Droplets className={cls} />;
  }
}

export default function VirtualSmartMeterPage() {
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
    toggleAppliance,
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
            <StatusBadge tone={connectionTone} label={`WebSocket: ${connectionLabel}`} />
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
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
          {appliances.map((app) => {
            const isOn = app.status === "ON";
            return (
              <div
                key={app.appliance_id}
                className={`glass-panel rounded-2xl p-4 flex flex-col justify-between gap-4 transition ${
                  isOn ? "border-glow/40" : "opacity-80"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <ApplianceIcon iconKey={app.iconKey} active={isOn} />
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-foreground">{app.name}</p>
                      <p className="font-mono text-[10px] uppercase text-muted-foreground">
                        {app.appliance_id}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={isOn}
                    aria-label={`Toggle ${app.name}`}
                    onClick={() => toggleAppliance(app.appliance_id)}
                    className={`inline-flex shrink-0 items-center gap-1 rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition ${
                      isOn
                        ? "bg-glow text-black"
                        : "border border-hairline bg-card text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <Power className="size-3" />
                    {app.status}
                  </button>
                </div>

                <div className="flex items-baseline justify-between border-t border-hairline pt-3">
                  <span className="text-xs text-muted-foreground">Power</span>
                  <span className="font-mono text-lg font-semibold tabular-nums text-foreground">
                    {isOn ? `${app.currentPowerW} W` : "0 W"}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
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
              onChange={(e) => setTransmissionIntervalSec(Number(e.target.value))}
              className="rounded-full border border-hairline bg-background px-3 py-1.5 font-mono text-xs text-foreground"
            >
              <option value={1}>1s</option>
              <option value={2}>2s</option>
              <option value={5}>5s</option>
            </select>
          </label>
        </div>

        <div className="flex items-center gap-2 font-mono text-xs text-muted-foreground">
          <Radio className={`size-3.5 ${isRunning ? "text-glow animate-pulse" : "text-muted-foreground"}`} />
          <span>
            {isRunning
              ? `Transmitting readings every ${transmissionIntervalSec}s${lastTx ? ` · Last: ${lastTx.timestamp.slice(11, 19)} UTC (${lastTx.totalPowerW} W)` : ""}`
              : "Simulation stopped · Readings not being transmitted"}
          </span>
        </div>
      </footer>
    </div>
  );
}
