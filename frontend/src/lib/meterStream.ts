import type {
  TransmissionLogEntry,
  VirtualMeterReadingPayload as Reading,
} from "../types/virtualMeter";

type Log = Omit<TransmissionLogEntry, "id">;
type Status = "connected" | "connecting" | "disconnected" | "error";
type Reply =
  | { type: "ack"; timestamp: string }
  | { type: "error"; detail: string };

function decode(raw: string): Reply | null {
  try {
    const msg = JSON.parse(raw);
    if (msg?.type === "ack" && typeof msg.timestamp === "string")
      return { type: "ack", timestamp: msg.timestamp };
    if (msg?.type === "error" && typeof msg.detail === "string")
      return { type: "error", detail: msg.detail };
  } catch {
    /* Ignore malformed messages. They cannot confirm delivery. */
  }
  return null;
}

// One outstanding reading keeps server-side analysis from building a backlog.
// The server echoes its timestamp. A missing acknowledgement is a failed heartbeat.
export function startMeterStream(
  base: string,
  seconds: number,
  read: () => Reading | null,
  status: (s: Status) => void,
  log: (entry: Log) => void,
) {
  const root = new URL(
    (base || window.location.origin).replace(/\/+$/, "") +
      "/api/v1/virtual-meter/",
    window.location.origin,
  );
  const url = new URL("ws", root);
  url.protocol = root.protocol === "https:" ? "wss:" : "ws:";
  let socket: WebSocket | null = null,
    pending: Reading | null = null;
  let retry = 0,
    watch = 0,
    attempt = 0,
    closed = false;
  let request: AbortController | null = null;
  function record(p: Reading, transport: Log["transport"], error?: string) {
    log({
      timestamp: p.timestamp,
      transport,
      status: error === undefined ? "ok" : "error",
      totalPowerW: p.total_power_w,
      overload: p.overload,
      detail:
        error ??
        (transport === "ws" ? "WebSocket acknowledged" : "HTTP accepted"),
    });
  }
  function reconnect() {
    if (closed) return;
    const previous = socket;
    socket = null;
    previous?.close();
    window.clearTimeout(watch);
    if (pending) record(pending, "ws", "No acknowledgement received");
    pending = null;
    status("error");
    retry = window.setTimeout(
      connect,
      Math.min(30000, 1000 * 2 ** Math.min(attempt++, 5)),
    );
  }
  function connect() {
    if (closed) return;
    status("connecting");
    try {
      const ws = new WebSocket(url.href);
      socket = ws;
      watch = window.setTimeout(reconnect, 10000);
      ws.onopen = () => {
        if (socket === ws) {
          window.clearTimeout(watch);
          status("connected");
        }
      };
      ws.onerror = ws.onclose = () => {
        if (socket === ws) reconnect();
      };
      ws.onmessage = (event) => {
        if (socket !== ws || !pending) return;
        const reply = decode(event.data);
        if (
          !reply ||
          (reply.type === "ack" && reply.timestamp !== pending.timestamp)
        )
          return;
        window.clearTimeout(watch);
        record(
          pending,
          "ws",
          reply.type === "error" ? reply.detail : undefined,
        );
        pending = null;
        attempt = 0;
      };
    } catch {
      reconnect();
    }
  }
  async function send() {
    if (closed || pending || request) return;
    const p = read();
    if (!p) return;
    const online = socket?.readyState === WebSocket.OPEN;
    if (p.total_power_w > 100000 || p.current > 500 || p.voltage <= 0) {
      record(
        p,
        online ? "ws" : "rest",
        "Reading exceeds meter range. Transmission skipped.",
      );
      return;
    }
    if (online && socket) {
      pending = p;
      watch = window.setTimeout(reconnect, 20000);
      try {
        socket.send(JSON.stringify(p));
      } catch {
        reconnect();
      }
      return;
    }
    const controller = new AbortController();
    request = controller;
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    try {
      const res = await fetch(new URL("readings", root), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(p),
        signal: controller.signal,
      });
      if (!res.ok) throw Error("HTTP " + res.status);
      const result = await res.json();
      if (result?.accepted !== true || result.timestamp !== p.timestamp)
        throw Error("Unconfirmed HTTP reading");
      if (!closed) record(p, "rest");
    } catch (e) {
      if (!closed)
        record(
          p,
          "rest",
          controller.signal.aborted ? "HTTP timeout" : (e as Error).message,
        );
    } finally {
      window.clearTimeout(timeout);
      request = null;
    }
  }
  connect();
  const timer = window.setInterval(send, Math.max(1, seconds) * 1000);
  return () => {
    closed = true;
    window.clearInterval(timer);
    window.clearTimeout(watch);
    window.clearTimeout(retry);
    request?.abort();
    const ws = socket;
    socket = null;
    ws?.close();
  };
}
