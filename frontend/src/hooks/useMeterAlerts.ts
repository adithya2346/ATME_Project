import { useCallback, useEffect, useRef, useState } from "react";
import type {
  ApplianceState,
  VirtualMeterAiAnalysis,
  LoadZone,
} from "../types/virtualMeter";

export const titles = {
  high: "Near limit",
  overload: "Overload",
  clear: "Load reduced",
  appliance: "Appliance above limit",
  anomaly: "Unusual consumption",
  online: "Meter connected",
  offline: "Connection lost",
};
export type AlertKind = keyof typeof titles;
export type MeterNotice = {
  id: string;
  kind: AlertKind;
  time: number;
  message: string;
  read: boolean;
};
type Panel = "inbox" | "limit" | "review" | null;
type Saved = { limit: number; alerts: MeterNotice[] };

export function validLimit(w: number) {
  return Number.isInteger(w) && w >= 1 && w <= 100000;
}
export function zone(w: number, limit: number): LoadZone {
  return w > limit ? "overload" : w * 100 >= limit * 80 ? "high" : "normal";
}

function restore(key: string): Saved {
  const fallback = { limit: 4000, alerts: [] };
  try {
    const raw = JSON.parse(localStorage.getItem(key) ?? "null");
    if (!raw) return fallback;
    const alerts = Array.isArray(raw.alerts)
      ? raw.alerts
          .filter(
            (a: MeterNotice) =>
              a &&
              typeof a.id === "string" &&
              Object.hasOwn(titles, a.kind) &&
              Number.isFinite(a.time) &&
              typeof a.message === "string" &&
              typeof a.read === "boolean",
          )
          .slice(0, 50)
      : [];
    return {
      limit: validLimit(raw.limit) ? raw.limit : fallback.limit,
      alerts,
    };
  } catch {
    return fallback;
  }
}

const watts = (w: number) => w.toLocaleString() + " W";
type Inputs = {
  scope?: string;
  wattsNow: number;
  appliances: ApplianceState[];
  connection: string;
};

export function useMeterAlerts({
  scope,
  wattsNow,
  appliances,
  connection,
}: Inputs) {
  const key = "energix.notifications.v1:" + (scope ?? "local");
  const [saved, setSaved] = useState(() => restore(key));
  const [temporary, setTemporary] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [incident, setIncident] = useState<string | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [until, setUntil] = useState(0);
  const { alerts, limit } = saved;
  const loadZone = zone(wattsNow, limit);
  const reading = useRef(wattsNow);
  useEffect(() => {
    reading.current = wattsNow;
  }, [wattsNow]);
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(saved));
      setTemporary(false);
    } catch {
      setTemporary(true);
    }
  }, [key, saved]);

  const add = useCallback(
    (
      kind: AlertKind,
      message: string,
      id: string = crypto.randomUUID?.() ?? Date.now() + "-" + Math.random(),
    ) => {
      const notice = { id, kind, message, time: Date.now(), read: false };
      setSaved((prev) =>
        prev.alerts.some((a) => a.id === id)
          ? prev
          : { ...prev, alerts: [notice, ...prev.alerts.slice(0, 49)] },
      );
      return id;
    },
    [],
  );
  const mark = useCallback((id?: string) => {
    setSaved((prev) => ({
      ...prev,
      alerts: prev.alerts.map((a) =>
        !id || a.id === id ? { ...a, read: true } : a,
      ),
    }));
  }, []);
  const setLimit = useCallback((limit: number) => {
    if (validLimit(limit)) setSaved((prev) => ({ ...prev, limit }));
  }, []);

  // Use the exact zone for display. Latch alerts until a sustained recovery.
  const near = useRef(false);
  // Once a reading falls back under the limit, a brief rebound must not reopen
  // the modal. The banner still provides access until this incident clears.
  useEffect(() => {
    if (incident && loadZone !== "overload") setAcknowledged(true);
  }, [incident, loadZone]);
  const belowReset = wattsNow * 100 <= limit * 97;
  const belowNear = wattsNow * 100 <= limit * 77;
  useEffect(() => {
    if (loadZone === "overload" && incident) return;
    const delay = incident && !belowReset ? 12000 : 1500;
    const timer = window.setTimeout(() => {
      const w = reading.current;
      const message =
        watts(w) + " of " + watts(limit) + " on the virtual meter.";
      if (loadZone === "overload") {
        near.current = true;
        setIncident(add("overload", message));
        setAcknowledged(false);
      } else if (incident) {
        add("clear", message);
        setIncident(null);
        setAcknowledged(false);
        near.current = !belowNear;
      } else if (loadZone === "high" && !near.current) {
        near.current = true;
        add("high", message);
      } else if (belowNear && near.current) {
        near.current = false;
        add("clear", message);
      }
    }, delay);
    return () => window.clearTimeout(timer);
  }, [loadZone, limit, incident, belowReset, belowNear, add]);

  const warned = useRef(new Set<string>());
  useEffect(() => {
    const active = new Set(appliances.map((a) => a.appliance_id));
    for (const id of warned.current)
      if (!active.has(id)) warned.current.delete(id);
    for (const a of appliances) {
      const max = (a.inventory.limitW ?? 0) * a.inventory.quantity;
      if (!max || a.currentPowerW <= max * 0.97) {
        warned.current.delete(a.appliance_id);
        continue;
      }
      if (a.currentPowerW > max && !warned.current.has(a.appliance_id)) {
        warned.current.add(a.appliance_id);
        add(
          "appliance",
          a.name +
            " drew " +
            watts(a.currentPowerW) +
            " against a " +
            watts(max) +
            " group limit.",
        );
      }
    }
  }, [appliances, add]);
  const previous = useRef("");
  useEffect(() => {
    if (connection === "connecting" || connection === previous.current) return;
    if (connection === "connected")
      add("online", "WebSocket connected to the virtual meter.");
    if (connection === "error")
      add("offline", "WebSocket unavailable. Retrying automatically.");
    previous.current = connection;
  }, [connection, add]);
  const reportAnalysis = useCallback(
    (data: VirtualMeterAiAnalysis) => {
      const anomaly = data?.anomaly_detection;
      if (anomaly?.anomaly_detected === true && anomaly.timestamp) {
        add(
          "anomaly",
          "The anomaly model flagged the virtual meter at " +
            anomaly.timestamp +
            ".",
          "anomaly-" + anomaly.timestamp,
        );
      }
    },
    [add],
  );
  useEffect(() => {
    if (!until) return;
    const timer = window.setTimeout(
      () => setUntil(0),
      Math.max(0, until - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [until]);
  function dismiss(snooze: boolean) {
    if (incident) mark(incident);
    setAcknowledged(!snooze);
    setUntil(snooze ? Date.now() + 10 * 60000 : 0);
    setPanel(null);
  }
  const automatic =
    !!incident && loadZone === "overload" && !acknowledged && !until;
  return {
    alerts,
    limit,
    setLimit,
    loadZone,
    temporary,
    mark,
    reportAnalysis,
    panel,
    setPanel,
    automatic,
    until,
    dismiss,
    acknowledged,
    resume: () => setUntil(0),
  };
}
