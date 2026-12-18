import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { API_BASE_URL } from "../lib/api";
import type {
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

import { CATALOGUE_BY_ID } from "../features/myAppliances/catalogue";
import type { MyApplianceInventoryItem } from "../features/myAppliances/types";
import {
  loadMyAppliancesFromStorage,
  saveMyAppliancesToStorage,
  clearMyAppliancesStorage,
  type StorageLoadResult,
} from "../features/myAppliances/storage";

const MAX_TICK_HISTORY = 1800;
const acId = "luxury-air-conditioner";

function configure(
  item: MyApplianceInventoryItem,
  old?: ApplianceState,
): ApplianceState {
  const type = CATALOGUE_BY_ID.get(item.catalogueId)!;
  const nominalPowerW = (item.ratedPowerW ?? 0) * item.quantity;
  const on = old?.status === "ON" && nominalPowerW > 0;
  return {
    inventory: item,
    appliance_id: item.catalogueId,
    name: item.displayName || type.name,
    iconKey: type.iconKey,
    circuit:
      item.roomId === "kitchen"
        ? "kitchen"
        : item.roomId === "balcony-utility"
          ? "laundry"
          : type.iconKey === "air-vent"
            ? "hvac"
            : "electronics",
    nominalPowerW,
    minPowerW: Math.max(0, Math.round(nominalPowerW * 0.95)),
    maxPowerW: Math.round(nominalPowerW * 1.05),
    status: on ? "ON" : "OFF",
    currentPowerW: on
      ? old.nominalPowerW === nominalPowerW
        ? old.currentPowerW
        : nominalPowerW
      : 0,
    history: old?.history ?? [],
    energyKwh: old?.energyKwh ?? 0,
  };
}

interface VirtualMeterContextValue {
  storage: Omit<StorageLoadResult, "items">;
  updateInventory: (items: MyApplianceInventoryItem[], reset?: boolean) => void;
  dismissStorageNotice: () => void;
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

const VirtualMeterContext = createContext<VirtualMeterContextValue | null>(
  null,
);

export function VirtualMeterProvider({
  children,
  accountScope,
}: {
  children: React.ReactNode;
  accountScope?: string;
}) {
  return (
    <MeterSession key={accountScope} accountScope={accountScope}>
      {children}
    </MeterSession>
  );
}
function MeterSession({
  children,
  accountScope,
}: {
  children: React.ReactNode;
  accountScope?: string;
}) {
  const [runState, setRunState] = useState<SimulationRunState>(() =>
    typeof window !== "undefined" &&
    window.location.pathname === "/virtual-smart-meter"
      ? "running"
      : "paused",
  );
  const [{ appliances, storage }, setInventory] = useState(() => {
    const { items, ...storage } = loadMyAppliancesFromStorage(accountScope);
    return { appliances: items.map((item) => configure(item)), storage };
  });
  const setAppliances = useCallback(
    (change: (prev: ApplianceState[]) => ApplianceState[]) => {
      setInventory((prev) => ({
        ...prev,
        appliances: change(prev.appliances),
      }));
    },
    [],
  );
  const updateInventory = useCallback(
    (items: MyApplianceInventoryItem[], reset = false) => {
      if (
        items.some(
          (item) =>
            !item.ratedPowerW &&
            appliances.some(
              (a) => a.appliance_id === item.catalogueId && a.status === "ON",
            ),
        )
      ) {
        setInventory((prev) => ({
          ...prev,
          storage: {
            ...prev.storage,
            notice:
              "Switch this virtual appliance off before clearing its wattage.",
          },
        }));
        return;
      }
      const result = reset
        ? clearMyAppliancesStorage(accountScope)
        : saveMyAppliancesToStorage(items, accountScope);
      setInventory((prev) => ({
        appliances: items.map((item) =>
          configure(
            item,
            prev.appliances.find((a) => a.appliance_id === item.catalogueId),
          ),
        ),
        storage: {
          storageAvailable: result.storageAvailable,
          savedAt: result.savedAt,
          notice: result.notice ?? (reset ? "Browser inventory reset." : null),
        },
      }));
    },
    [accountScope, appliances],
  );
  const dismissStorageNotice = () =>
    setInventory((prev) => ({
      ...prev,
      storage: { ...prev.storage, notice: null },
    }));
  const hasConfigured = appliances.some((a) => a.nominalPowerW > 0);
  const [totalEnergyKwh, setTotalEnergyKwh] = useState<number>(0);
  const [voltage, setVoltage] = useState<number>(230.0);
  const [frequency, setFrequency] = useState<number>(50.0);
  const [maxCapacityW, setMaxCapacityW] = useState<number>(4000);
  const [warningThresholdPct, setWarningThresholdPct] = useState<number>(80);
  const [ticks, setTicks] = useState<MeterTickPoint[]>([]);
  const [alerts, setAlerts] = useState<OverloadAlert[]>([]);

  const [streamingEnabled, setStreamingEnabled] = useState<boolean>(true);
  const [transmissionIntervalSec, setTransmissionIntervalSec] =
    useState<number>(2);
  const [backendUrl, setBackendUrl] = useState<string>(API_BASE_URL);
  const [connectionStatus, setConnectionStatus] = useState<
    "connected" | "connecting" | "disconnected" | "error"
  >("disconnected");
  const [transmissionLogs, setTransmissionLogs] = useState<
    TransmissionLogEntry[]
  >([]);
  const [aiAnalysis, setAiAnalysis] = useState<VirtualMeterAiAnalysis | null>(
    null,
  );
  const [analyzingAi, setAnalyzingAi] = useState<boolean>(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const spikeBoostRef = useRef<number>(0);
  const prevOverloadRef = useRef<boolean>(false);
  const wsRef = useRef<WebSocket | null>(null);
  const tickCountRef = useRef<number>(0);
  const latestPayloadRef = useRef<VirtualMeterReadingPayload | null>(null);

  const totalPowerW = useMemo(
    () =>
      Math.round(
        appliances.reduce(
          (sum, a) => sum + (a.status === "ON" ? a.currentPowerW : 0),
          0,
        ),
      ),
    [appliances],
  );
  const current = useMemo(
    () => Number((totalPowerW / Math.max(voltage, 1)).toFixed(2)),
    [totalPowerW, voltage],
  );
  const loadPct = useMemo(
    () => Number(((totalPowerW / Math.max(maxCapacityW, 1)) * 100).toFixed(1)),
    [totalPowerW, maxCapacityW],
  );
  const isOverload = totalPowerW > maxCapacityW;
  const excessPowerW = Math.max(0, totalPowerW - maxCapacityW);
  const loadZone: LoadZone = isOverload
    ? "overload"
    : loadPct >= warningThresholdPct
      ? "high"
      : "normal";
  const activeCount = useMemo(
    () => appliances.filter((a) => a.status === "ON").length,
    [appliances],
  );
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
  }, [
    appliances,
    voltage,
    current,
    frequency,
    totalPowerW,
    totalEnergyKwh,
    maxCapacityW,
    isOverload,
  ]);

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

  const sample = useRef({ appliances, totalEnergyKwh });
  useEffect(() => {
    sample.current = { appliances, totalEnergyKwh };
  }, [appliances, totalEnergyKwh]);

  // 1-second simulation physics loop (persists across page navigation!)
  useEffect(() => {
    if (runState !== "running" || !hasConfigured) return;

    const timer = window.setInterval(() => {
      const now = new Date();
      const nowIso = now.toISOString();
      const label = now.toTimeString().slice(0, 8);
      const spike = spikeBoostRef.current;
      if (spikeBoostRef.current > 0) {
        spikeBoostRef.current = Math.max(
          0,
          Math.round(spikeBoostRef.current * 0.65),
        );
      }

      const { appliances: prevApps, totalEnergyKwh: prevKwh } = sample.current;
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
        let nextW = Math.min(
          app.maxPowerW,
          Math.max(
            app.minPowerW,
            (app.currentPowerW || app.nominalPowerW) + delta,
          ),
        );
        if (app.appliance_id === acId && spike > 0) {
          nextW = nextW + spike;
        }
        nextW = Math.round(nextW);
        const kwhInc = (nextW * (1 / 3600)) / 1000;
        sumW += nextW;
        return {
          ...app,
          currentPowerW: nextW,
          energyKwh: app.energyKwh + kwhInc,
          history: [...app.history.slice(-59), { t: label, w: nextW }],
        };
      });

      const nextV = Number(
        (230.0 - sumW * 0.0005 + (Math.random() - 0.5) * 0.6).toFixed(2),
      );
      const nextF = Number((50.0 + (Math.random() - 0.5) * 0.06).toFixed(2));
      const nextI = Number((sumW / Math.max(nextV, 1)).toFixed(2));
      const kwhTick = (sumW * (1 / 3600)) / 1000;

      setVoltage(nextV);
      setFrequency(nextF);

      const updatedKwh = prevKwh + kwhTick;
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
          loadPct: Number(
            ((sumW / Math.max(maxCapacityW, 1)) * 100).toFixed(1),
          ),
          activeAppliances: nextApps.filter((a) => a.status === "ON").length,
          overload: sumW > maxCapacityW,
          topAppliances: topMap,
        },
      ]);
      setTotalEnergyKwh(updatedKwh);
      setAppliances(() => nextApps);
    }, 1000);

    return () => window.clearInterval(timer);
  }, [runState, maxCapacityW, hasConfigured, setAppliances]);

  // WebSocket + REST Data Transmission Service
  const pushLog = useCallback((entry: Omit<TransmissionLogEntry, "id">) => {
    setTransmissionLogs((prev) => [
      { ...entry, id: `tx-${Date.now()}-${Math.random()}` },
      ...prev.slice(0, 39),
    ]);
  }, []);

  useEffect(() => {
    if (!hasConfigured || !streamingEnabled || runState !== "running") {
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

    const txTimer = window.setInterval(
      async () => {
        tickCountRef.current += 1;
        const payload = latestPayloadRef.current;
        if (!payload) return;
        if (
          payload.total_power_w > 100000 ||
          payload.current > 500 ||
          payload.voltage <= 0
        ) {
          setConnectionStatus("error");
          pushLog({
            timestamp: payload.timestamp,
            transport: "rest",
            status: "error",
            totalPowerW: payload.total_power_w,
            overload: payload.overload,
            detail:
              "Reading exceeds the supported meter range. Transmission skipped.",
          });
          return;
        }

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
      },
      Math.max(1, transmissionIntervalSec) * 1000,
    );

    return () => {
      disposed = true;
      window.clearInterval(txTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [
    hasConfigured,
    streamingEnabled,
    runState,
    backendUrl,
    transmissionIntervalSec,
    pushLog,
  ]);

  const toggleAppliance = useCallback(
    (applianceId: string) => {
      setAppliances((prev) =>
        prev.map((a) => {
          if (a.appliance_id !== applianceId || !a.nominalPowerW) return a;
          const nextStatus = a.status === "ON" ? "OFF" : "ON";
          return {
            ...a,
            status: nextStatus,
            currentPowerW: nextStatus === "ON" ? a.nominalPowerW : 0,
          };
        }),
      );
    },
    [setAppliances],
  );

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
    setAppliances((prev) =>
      prev.map((a) => ({ ...a, energyKwh: 0, history: [] })),
    );
    setTotalEnergyKwh(0);
    setTicks([]);
    setAlerts([]);
    setAiAnalysis(null);
    setAiError(null);
    setRunState("running");
    const base = backendUrl.replace(/\/+$/, "");
    void fetch(`${base}/api/v1/virtual-meter/readings`, {
      method: "DELETE",
    }).catch(() => {});
  }, [backendUrl, setAppliances]);

  const applyScenario = useCallback(
    (scenario: ScenarioKey) => {
      spikeBoostRef.current = 0;
      const scenarioOnMap: Record<ScenarioKey, Set<string>> = {
        normal: new Set([
          "basic-ceiling-fan",
          "basic-refrigerator",
          "led-light",
          "basic-television",
        ]),
        high: new Set([
          acId,
          "basic-refrigerator",
          "basic-washing-machine",
          "luxury-microwave-oven",
        ]),
        overload: new Set([
          acId,
          "basic-refrigerator",
          "basic-washing-machine",
          "luxury-microwave-oven",
          "basic-electric-water-heater-geyser",
          "basic-ceiling-fan",
        ]),
        unusual_spike: new Set([
          acId,
          "basic-refrigerator",
          "basic-ceiling-fan",
          "led-light",
        ]),
      };
      const targetOn = scenarioOnMap[scenario];
      if (scenario === "unusual_spike") {
        spikeBoostRef.current = 1800;
      }
      setAppliances((prev) =>
        prev.map((a) => {
          const isOn =
            a.status === "ON" ||
            (a.nominalPowerW > 0 && targetOn.has(a.appliance_id));
          return {
            ...a,
            status: isOn ? "ON" : "OFF",
            currentPowerW: isOn
              ? a.nominalPowerW +
                (scenario === "unusual_spike" && a.appliance_id === acId
                  ? 1800
                  : 0)
              : 0,
          };
        }),
      );
      setRunState("running");
    },
    [setAppliances],
  );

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
    updateInventory,
    storage,
    dismissStorageNotice,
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

  return (
    <VirtualMeterContext.Provider value={value}>
      {children}
    </VirtualMeterContext.Provider>
  );
}

export function useOptionalVirtualMeter(): VirtualMeterContextValue | null {
  return useContext(VirtualMeterContext);
}

export function useVirtualMeter() {
  const ctx = useContext(VirtualMeterContext);
  if (!ctx) {
    throw new Error(
      "useVirtualMeter must be used inside VirtualMeterProvider.",
    );
  }
  return ctx;
}
