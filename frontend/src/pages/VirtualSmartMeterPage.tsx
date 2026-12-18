import { useEffect } from "react";
import { Play, Radio, Square } from "lucide-react";
import { DeviceGrid } from "../features/myAppliances/components/DeviceControls";
import { MeterAnalytics } from "../components/MeterAnalytics";
import "../meter.css";
import { useVirtualMeter } from "../context/VirtualMeterContext";

export default function VirtualSmartMeterPage({
  onManage,
}: {
  onManage?: () => void;
}) {
  const {
    runState,
    appliances,

    connectionStatus,
    transmissionIntervalSec,

    setTransmissionIntervalSec,

    startSimulation,
    stopSimulation,
    ensureStarted,
  } = useVirtualMeter();

  useEffect(() => {
    ensureStarted();
  }, [ensureStarted]);

  const isRunning = runState === "running";
  const configured = appliances.some((a) => a.nominalPowerW > 0);
  return (
    <div className="meter">
      <header>
        <div>
          <h1>Virtual Smart Meter</h1>
          <span
            className="socket"
            data-connected={connectionStatus === "connected"}
            role="status"
          >
            <Radio size={16} /> WebSocket: {connectionStatus}
          </span>
        </div>
        <div className="meter-actions">
          <label>
            Send every{" "}
            <select
              aria-label="Transmission interval"
              value={transmissionIntervalSec}
              onChange={(e) =>
                setTransmissionIntervalSec(Number(e.target.value))
              }
            >
              {[1, 2, 5].map((n) => (
                <option key={n} value={n}>
                  {n}s
                </option>
              ))}
            </select>
          </label>
          <button
            className="action primary"
            disabled={isRunning || !configured}
            onClick={startSimulation}
          >
            <Play /> Start Simulation
          </button>
          <button
            className="action"
            disabled={!isRunning}
            onClick={stopSimulation}
          >
            <Square /> Stop Simulation
          </button>
        </div>
      </header>
      <MeterAnalytics />
      <header>
        <h2>Virtual appliances</h2>
        {onManage && (
          <button className="action" onClick={onManage}>
            Manage appliances
          </button>
        )}
      </header>
      {!configured && (
        <div className="device-empty">
          <h2>Set up your virtual load</h2>
          <p>Add an appliance with a power rating to start readings.</p>
        </div>
      )}
      <DeviceGrid />
    </div>
  );
}
