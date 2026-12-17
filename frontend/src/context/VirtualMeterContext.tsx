import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE_URL } from "../lib/api";
import type {
  ApplianceConfig,
  ApplianceState,
  LoadZone,
  MeterTickPoint,
  OverloadAlert,
  ScenarioKey,
  SimulationRunState,
  TransmissionLogEntry,
  VirtualMeterAiAnalysis,
  VirtualMeterReadingPayload,
} from "../types/virtualMeter";

export const DEFAULT_APPLIANCES: ApplianceConfig[] = [
  { appliance_id: "AC001", name: "Air Conditioner", iconKey: "ac", circuit: "hvac", minPowerW: 1500, maxPowerW: 2200, nominalPowerW: 1950 },
  { appliance_id: "FR001", name: "Refrigerator", iconKey: "fridge", circuit: "laundry", minPowerW: 140, maxPowerW: 320, nominalPowerW: 240 },
  { appliance_id: "FN001", name: "Ceiling Fan", iconKey: "fan", circuit: "laundry", minPowerW: 55, maxPowerW: 85, nominalPowerW: 75 },
  { appliance_id: "TV001", name: "Television", iconKey: "tv", circuit: "electronics", minPowerW: 90, maxPowerW: 160, nominalPowerW: 125 },
  { appliance_id: "WM001", name: "Washing Machine", iconKey: "washer", circuit: "laundry", minPowerW: 550, maxPowerW: 950, nominalPowerW: 780 },
  { appliance_id: "MW001", name: "Microwave", iconKey: "microwave", circuit: "kitchen", minPowerW: 1050, maxPowerW: 1350, nominalPowerW: 1200 },
  { appliance_id: "WH001", name: "Water Heater", iconKey: "heater", circuit: "hvac", minPowerW: 1800, maxPowerW: 2350, nominalPowerW: 2050 },
  { appliance_id: "LD001", name: "LED Lights", iconKey: "light", circuit: "laundry", minPowerW: 40, maxPowerW: 120, nominalPowerW: 80 },
  { appliance_id: "PC001", name: "Desktop Computer", iconKey: "desktop", circuit: "electronics", minPowerW: 180, maxPowerW: 350, nominalPowerW: 260 },
  { appliance_id: "LP001", name: "Laptop", iconKey: "laptop", circuit: "electronics", minPowerW: 45, maxPowerW: 95, nominalPowerW: 65 },
  { appliance_id: "IR001", name: "Electric Iron", iconKey: "iron", circuit: "laundry", minPowerW: 1000, maxPowerW: 1400, nominalPowerW: 1200 },
  { appliance_id: "WP001", name: "Water Pump", iconKey: "pump", circuit: "hvac", minPowerW: 600, maxPowerW: 900, nominalPowerW: 750 },
  { appliance_id: "OV001", name: "Electric Oven", iconKey: "oven", circuit: "kitchen", minPowerW: 1600, maxPowerW: 2200, nominalPowerW: 1850 },
  { appliance_id: "DW001", name: "Dishwasher", iconKey: "dishwasher", circuit: "kitchen", minPowerW: 1100, maxPowerW: 1500, nominalPowerW: 1300 },
  { appliance_id: "PU001", name: "Water Purifier", iconKey: "purifier", circuit: "kitchen", minPowerW: 25, maxPowerW: 50, nominalPowerW: 35 },
];

const DEFAULT_ON_IDS = new Set(["FR001", "FN001", "LD001"]);
const MAX_TICK_HISTORY = 1800; // 30 minutes at 1-second resolution

function createInitialAppliances(): ApplianceState[] {
  return DEFAULT_APPLIANCES.map((cfg) => ({
    ...cfg,
    status: DEFAULT_ON_IDS.has(cfg.appliance_id) ? "ON" : "OFF",
    currentPowerW: DEFAULT_ON_IDS.has(cfg.appliance_id) ? cfg.nominalPowerW : 0,
    energyKwh: 0,
    history: [],
  }));
}

interface VirtualMeterContextValue {
  meterId: string;
  runState: SimulationRunState;
  appliances: ApplianceState[];
  totalPowerW: number;
  totalEnergyKwh: number;
  voltage: number;
  current: number;
  frequency: number;
  maxCapacityW: number;
  warningThresholdPct: number;
  loadPct: number;
  loadZone: LoadZone;
  isOverload: boolean;
  excessPowerW: number;
  activeCount: number;
  topContributors: Array<{ name: string; powerW: number }>;
  ticks: MeterTickPoint[];
  alerts: OverloadAlert[];
  streamingEnabled: boolean;
  transmissionIntervalSec: number;
  backendUrl: string;
  connectionStatus: "connected" | "connecting" | "disconnected" | "error";
  transmissionLogs: TransmissionLogEntry[];
  aiAnalysis: VirtualMeterAiAnalysis | null;
  analyzingAi: boolean;
  aiError: string | null;
  setMaxCapacityW: (watts: number) => void;
  setWarningThresholdPct: (pct: number) => void;
  setBackendUrl: (url: string) => void;
  setTransmissionIntervalSec: (sec: number) => void;
  setStreamingEnabled: (enabled: boolean) => void;
  toggleAppliance: (applianceId: string) => void;
  startSimulation: () => void;
  stopSimulation: () => void;
  pauseSimulation: () => void;
  resumeSimulation: () => void;
  ensureStarted: () => void;
  resetSimulation: () => void;
  applyScenario: (scenario: ScenarioKey) => void;
  runAiAnalysis: () => Promise<void>;
}

const VirtualMeterContext = createContext<VirtualMeterContextValue | null>(null);

export function VirtualMeterProvider({ children }: { children: React.ReactNode }) {
  const [runState, setRunState] = useState<SimulationRunState>(() =>
    typeof window !== "undefined" && window.location.pathname === "/virtual-smart-meter"
      ? "running"
      : "paused",
  );
  const [appliances, setAppliances] = useState<ApplianceState[]>(createInitialAppliances);
  const [totalEnergyKwh, setTotalEnergyKwh] = useState<number>(0);
  const [voltage, setVoltage] = useState<number>(230.0);
  const [frequency, setFrequency] = useState<number>(50.0);
  const [maxCapacityW, setMaxCapacityW] = useState<number>(4000);
  const [warningThresholdPct, setWarningThresholdPct] = useState<number>(80);
  const [ticks, setTicks] = useState<MeterTickPoint[]>([]);
  const [alerts, setAlerts] = useState<OverloadAlert[]>([]);

  const [streamingEnabled, setStreamingEnabled] = useState<boolean>(true);
  const [transmissionIntervalSec, setTransmissionIntervalSec] = useState<number>(2);
  const [backendUrl, setBackendUrl] = useState<string>(API_BASE_URL);
  const [connectionStatus, setConnectionStatus] = useState<"connected" | "connecting" | "disconnected" | "error">("disconnected");
  const [transmissionLogs, setTransmissionLogs] = useState<TransmissionLogEntry[]>([]);
  const [aiAnalysis, setAiAnalysis] = useState<VirtualMeterAiAnalysis | null>(null);
  const [analyzingAi, setAnalyzingAi] = useState<boolean>(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const spikeBoostRef = useRef<number>(0);
  const prevOverloadRef = useRef<boolean>(false);
  const wsRef = useRef<WebSocket | null>(null);
  const tickCountRef = useRef<number>(0);
  const latestPayloadRef = useRef<VirtualMeterReadingPayload | null>(null);

  const totalPowerW = useMemo(
    () => Math.round(appliances.reduce((sum, a) => sum + (a.status === "ON" ? a.currentPowerW : 0), 0)),
    [appliances],
  );
  const current = useMemo(() => Number((totalPowerW / Math.max(voltage, 1)).toFixed(2)), [totalPowerW, voltage]);
  const loadPct = useMemo(
    () => Number(((totalPowerW / Math.max(maxCapacityW, 1)) * 100).toFixed(1)),
    [totalPowerW, maxCapacityW],
  );
  const isOverload = totalPowerW > maxCapacityW;
  const excessPowerW = Math.max(0, totalPowerW - maxCapacityW);
  const loadZone: LoadZone = isOverload ? "overload" : loadPct >= warningThresholdPct ? "high" : "normal";
  const activeCount = useMemo(() => appliances.filter((a) => a.status === "ON").length, [appliances]);
  const topContributors = useMemo(
    () =>
      appliances
        .filter((a) => a.status === "ON" && a.currentPowerW > 0)
        .sort((a, b) => b.currentPowerW - a.currentPowerW)
        .slice(0, 5)
        .map((a) => ({ name: a.name, powerW: Math.round(a.currentPowerW) })),
    [appliances],
  );

  // Build standard JSON payload from current state
  useEffect(() => {
    const nowIso = new Date().toISOString();
    latestPayloadRef.current = {
      action: "reading",
      timestamp: nowIso,
      meter_id: "VIRTUAL_METER_001",
      source: "virtual_smart_meter",
      voltage: Number(voltage.toFixed(2)),
      current,
      frequency: Number(frequency.toFixed(2)),
      total_power_w: totalPowerW,
      energy_kwh: Number(totalEnergyKwh.toFixed(6)),
      maximum_capacity_w: maxCapacityW,
      overload: isOverload,
      appliances: appliances.map((a) => ({
        appliance_id: a.appliance_id,
        name: a.name,
        status: a.status,
        power_w: Math.round(a.status === "ON" ? a.currentPowerW : 0),
      })),
    };
  }, [appliances, voltage, current, frequency, totalPowerW, totalEnergyKwh, maxCapacityW, isOverload]);

  // Overload transition detector & alert history
  useEffect(() => {
    const nowIso = new Date().toISOString();
    if (isOverload && !prevOverloadRef.current) {
      prevOverloadRef.current = true;
      setAlerts((prev) => [
        {
          id: `ov-${Date.now()}`,
          timestamp: nowIso,
          type: "OVERLOAD",
          totalPowerW,
          maxCapacityW,
          excessPowerW,
          topContributors,
          message: `OVERLOAD DETECTED! ${totalPowerW} W exceeds ${maxCapacityW} W limit by ${excessPowerW} W.`,
        },
        ...prev.slice(0, 49),
      ]);
    } else if (!isOverload && prevOverloadRef.current) {
      prevOverloadRef.current = false;
      setAlerts((prev) => [
        {
          id: `clr-${Date.now()}`,
          timestamp: nowIso,
          type: "CLEARED",
          totalPowerW,
          maxCapacityW,
          excessPowerW: 0,
          topContributors,
          message: `Overload cleared: load returned to ${totalPowerW} W (within ${maxCapacityW} W limit).`,
        },
        ...prev.slice(0, 49),
      ]);
    }
  }, [isOverload, totalPowerW, maxCapacityW, excessPowerW, topContributors]);

  // 1-second simulation physics loop (persists across page navigation!)
  useEffect(() => {
    if (runState !== "running") return;

    const timer = window.setInterval(() => {
      const now = new Date();
      const nowIso = now.toISOString();
      const label = now.toTimeString().slice(0, 8);
      const spike = spikeBoostRef.current;
      if (spikeBoostRef.current > 0) {
        spikeBoostRef.current = Math.max(0, Math.round(spikeBoostRef.current * 0.65));
      }

      setAppliances((prevApps) => {
        let sumW = 0;
        const nextApps = prevApps.map((app) => {
          if (app.status === "OFF") {
            return {
              ...app,
              currentPowerW: 0,
              history: [...app.history.slice(-59), { t: label, w: 0 }],
            };
          }
          const span = Math.max(4, (app.maxPowerW - app.minPowerW) * 0.08);
          const delta = (Math.random() - 0.5) * span;
          let nextW = Math.min(app.maxPowerW, Math.max(app.minPowerW, (app.currentPowerW || app.nominalPowerW) + delta));
          if (app.appliance_id === "AC001" && spike > 0) {
            nextW = nextW + spike;
          }
          nextW = Math.round(nextW);
          const kwhInc = (nextW * (1 / 3600)) / 1000;
          sumW += nextW;
          return {
            ...app,
            currentPowerW: nextW,
            energyKwh: Number((app.energyKwh + kwhInc).toFixed(6)),
            history: [...app.history.slice(-59), { t: label, w: nextW }],
          };
        });

        const nextV = Number((230.0 - sumW * 0.0005 + (Math.random() - 0.5) * 0.6).toFixed(2));
        const nextF = Number((50.0 + (Math.random() - 0.5) * 0.06).toFixed(2));
        const nextI = Number((sumW / Math.max(nextV, 1)).toFixed(2));
        const kwhTick = (sumW * (1 / 3600)) / 1000;

        setVoltage(nextV);
        setFrequency(nextF);
        setTotalEnergyKwh((prevKwh) => {
          const updatedKwh = Number((prevKwh + kwhTick).toFixed(6));
          const topMap: Record<string, number> = {};
          nextApps.forEach((a) => {
            if (a.status === "ON") topMap[a.name] = a.currentPowerW;
          });
          setTicks((prevTicks) => [
            ...prevTicks.slice(-(MAX_TICK_HISTORY - 1)),
            {
              timestamp: nowIso,
              label,
              totalPowerW: Math.round(sumW),
              energyKwhCumulative: updatedKwh,
              voltage: nextV,
              current: nextI,
              frequency: nextF,
              loadPct: Number(((sumW / Math.max(maxCapacityW, 1)) * 100).toFixed(1)),
              activeAppliances: nextApps.filter((a) => a.status === "ON").length,
              overload: sumW > maxCapacityW,
              topAppliances: topMap,
            },
          ]);
          return updatedKwh;
        });

        return nextApps;
      });
    }, 1000);

    return () => window.clearInterval(timer);
  }, [runState, maxCapacityW]);

  // WebSocket + REST Data Transmission Service
  const pushLog = useCallback((entry: Omit<TransmissionLogEntry, "id">) => {
    setTransmissionLogs((prev) => [{ ...entry, id: `tx-${Date.now()}-${Math.random()}` }, ...prev.slice(0, 39)]);
  }, []);

  useEffect(() => {
    if (!streamingEnabled || runState !== "running") {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      setConnectionStatus("disconnected");
      return;
    }

    const base = backendUrl.replace(/\/+$/, "");
    const wsBase = base.replace(/^http/, "ws");
    let disposed = false;

    const connectWs = () => {
      if (disposed || typeof WebSocket === "undefined") return;
      try {
        setConnectionStatus("connecting");
        const ws = new WebSocket(`${wsBase}/api/v1/virtual-meter/ws`);
        wsRef.current = ws;
        ws.onopen = () => {
          if (!disposed) setConnectionStatus("connected");
        };
        ws.onerror = () => {
          if (!disposed) setConnectionStatus("error");
        };
        ws.onclose = () => {
          if (!disposed) setConnectionStatus("disconnected");
        };
      } catch {
        setConnectionStatus("error");
      }
    };

    connectWs();

    const txTimer = window.setInterval(async () => {
      tickCountRef.current += 1;
      const payload = latestPayloadRef.current;
      if (!payload) return;

      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify(payload));
          pushLog({
            timestamp: payload.timestamp,
            transport: "ws",
            status: "ok",
            totalPowerW: payload.total_power_w,
            overload: payload.overload,
            detail: "WebSocket stream ACK",
          });
          return;
        } catch {
          // Fall through to REST
        }
      }

      // Automatic REST fallback + reconnect attempt
      try {
        const res = await fetch(`${base}/api/v1/virtual-meter/readings`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        setConnectionStatus("connected");
        pushLog({
          timestamp: payload.timestamp,
          transport: "rest",
          status: "ok",
          totalPowerW: payload.total_power_w,
          overload: payload.overload,
          detail: "REST POST /readings ok",
        });
      } catch (err) {
        setConnectionStatus("error");
        pushLog({
          timestamp: payload.timestamp,
          transport: "rest",
          status: "error",
          totalPowerW: payload.total_power_w,
          overload: payload.overload,
          detail: (err as Error).message || "Transmission failed",
        });
      }
    }, Math.max(1, transmissionIntervalSec) * 1000);

    return () => {
      disposed = true;
      window.clearInterval(txTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [streamingEnabled, runState, backendUrl, transmissionIntervalSec, pushLog]);

  const toggleAppliance = useCallback((applianceId: string) => {
    setAppliances((prev) =>
      prev.map((a) => {
        if (a.appliance_id !== applianceId) return a;
        const nextStatus = a.status === "ON" ? "OFF" : "ON";
        return {
          ...a,
          status: nextStatus,
          currentPowerW: nextStatus === "ON" ? a.nominalPowerW : 0,
        };
      }),
    );
  }, []);

  const startSimulation = useCallback(() => setRunState("running"), []);
  const stopSimulation = useCallback(() => setRunState("stopped"), []);
  const pauseSimulation = useCallback(() => setRunState("paused"), []);
  const resumeSimulation = useCallback(() => setRunState("running"), []);
  const hasAutoStartedRef = useRef<boolean>(false);
  const ensureStarted = useCallback(() => {
    if (!hasAutoStartedRef.current) {
      hasAutoStartedRef.current = true;
      setRunState("running");
    }
  }, []);
  const resetSimulation = useCallback(() => {
    spikeBoostRef.current = 0;
    prevOverloadRef.current = false;
    setAppliances(createInitialAppliances());
    setTotalEnergyKwh(0);
    setTicks([]);
    setAlerts([]);
    setAiAnalysis(null);
    setAiError(null);
    setRunState("running");
    const base = backendUrl.replace(/\/+$/, "");
    void fetch(`${base}/api/v1/virtual-meter/readings`, { method: "DELETE" }).catch(() => {});
  }, [backendUrl]);

  const applyScenario = useCallback((scenario: ScenarioKey) => {
    spikeBoostRef.current = 0;
    const scenarioOnMap: Record<ScenarioKey, Set<string>> = {
      normal: new Set(["FN001", "FR001", "LD001", "TV001"]),
      high: new Set(["AC001", "FR001", "WM001", "MW001"]),
      overload: new Set(["AC001", "FR001", "WM001", "MW001", "WH001", "FN001"]),
      unusual_spike: new Set(["AC001", "FR001", "FN001", "LD001"]),
    };
    const targetOn = scenarioOnMap[scenario];
    if (scenario === "unusual_spike") {
      spikeBoostRef.current = 1800;
    }
    setAppliances((prev) =>
      prev.map((a) => {
        const isOn = targetOn.has(a.appliance_id);
        return {
          ...a,
          status: isOn ? "ON" : "OFF",
          currentPowerW: isOn ? a.nominalPowerW + (scenario === "unusual_spike" && a.appliance_id === "AC001" ? 1800 : 0) : 0,
        };
      }),
    );
    setRunState("running");
  }, []);

  const runAiAnalysis = useCallback(async () => {
    setAnalyzingAi(true);
    setAiError(null);
    try {
      const base = backendUrl.replace(/\/+$/, "");
      const payload = latestPayloadRef.current;
      const res = await fetch(`${base}/api/v1/virtual-meter/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          readings: payload ? [payload] : undefined,
          building_category: "Residential",
        }),
      });
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(txt || `HTTP ${res.status}`);
      }
      const data = (await res.json()) as VirtualMeterAiAnalysis;
      setAiAnalysis(data);
    } catch (err) {
      setAiError((err as Error).message || "AI analysis failed.");
    } finally {
      setAnalyzingAi(false);
    }
  }, [backendUrl]);

  const value: VirtualMeterContextValue = {
    meterId: "VIRTUAL_METER_001",
    runState,
    appliances,
    totalPowerW,
    totalEnergyKwh,
    voltage,
    current,
    frequency,
    maxCapacityW,
    warningThresholdPct,
    loadPct,
    loadZone,
    isOverload,
    excessPowerW,
    activeCount,
    topContributors,
    ticks,
    alerts,
    streamingEnabled,
    transmissionIntervalSec,
    backendUrl,
    connectionStatus,
    transmissionLogs,
    aiAnalysis,
    analyzingAi,
    aiError,
    setMaxCapacityW,
    setWarningThresholdPct,
    setBackendUrl,
    setTransmissionIntervalSec,
    setStreamingEnabled,
    toggleAppliance,
    startSimulation,
    stopSimulation,
    pauseSimulation,
    resumeSimulation,
    ensureStarted,
    resetSimulation,
    applyScenario,
    runAiAnalysis,
  };

  return <VirtualMeterContext.Provider value={value}>{children}</VirtualMeterContext.Provider>;
}

export function useOptionalVirtualMeter(): VirtualMeterContextValue | null {
  return useContext(VirtualMeterContext);
}

export function useVirtualMeter() {
  const ctx = useContext(VirtualMeterContext);
  if (!ctx) {
    throw new Error("useVirtualMeter must be used inside VirtualMeterProvider.");
  }
  return ctx;
}
