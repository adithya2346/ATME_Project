import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  Activity,
  Bell,
  BellOff,
  CheckCheck,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Power,
  Radio,
  ShieldCheck,
  SlidersHorizontal,
  TriangleAlert,
  X,
  Zap,
} from "lucide-react";
import {
  useOptionalVirtualMeter,
  useVirtualMeter,
} from "../context/VirtualMeterContext";
import { titles, validLimit, type MeterNotice } from "../hooks/useMeterAlerts";
import { ApplianceIcon } from "../features/myAppliances/components/ApplianceIcon";
import { CATALOGUE_BY_ID } from "../features/myAppliances/catalogue";
import { Card } from "./EnergyKit";
import "../alerts.css";

const watts = (n: number) => n.toLocaleString() + " W";
const clock = (ms: number) =>
  new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const zoneName = {
  normal: "Within limit",
  high: "Near limit",
  overload: "Overload",
};

function NoticeList({
  items,
  compact = false,
}: {
  items: MeterNotice[];
  compact?: boolean;
}) {
  const { notifications } = useVirtualMeter();
  if (!items.length)
    return (
      <p className="alert-empty">
        No alerts yet. Meter updates and usage warnings will appear here.
      </p>
    );
  return (
    <ul className="notice-list">
      {items.map((a) => {
        const good = a.kind === "online" || a.kind === "clear";
        const Icon = good
          ? CheckCircle2
          : a.kind === "anomaly"
            ? Activity
            : a.kind === "appliance"
              ? Zap
              : TriangleAlert;
        return (
          <li key={a.id} data-warn={!good} data-unread={!a.read}>
            <Icon size={18} aria-hidden="true" />
            <div>
              <div className="notice-heading">
                <b>{titles[a.kind]}</b>
                <time dateTime={new Date(a.time).toISOString()}>
                  {new Date(a.time).toLocaleDateString([], {
                    month: "short",
                    day: "numeric",
                  })}{" "}
                  · {clock(a.time)}
                </time>
              </div>
              <p>{a.message}</p>
              {!compact && !a.read && (
                <button
                  className="alert-link"
                  onClick={() => notifications.mark(a.id)}
                >
                  Mark read
                </button>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function RecentAlerts() {
  const meter = useOptionalVirtualMeter();
  if (!meter) return null;
  const { notifications: n } = meter;
  return (
    <Card className="recent-notices">
      <div className="alert-row">
        <h2>
          <Bell />
          Recent alerts
        </h2>
        <button className="alert-link" onClick={() => n.setPanel("inbox")}>
          View all <ChevronRight size={15} />
        </button>
      </div>
      <NoticeList items={n.alerts.slice(0, 3)} compact />
    </Card>
  );
}

export function LimitCard() {
  const meter = useOptionalVirtualMeter();
  if (!meter) return null;
  const {
    notifications: n,
    totalPowerW,
    maxCapacityW,
    loadPct,
    loadZone,
    appliances,
  } = meter;
  const configured = appliances.some((a) => a.nominalPowerW > 0);
  return (
    <Card className="power-limit">
      <div className="alert-row">
        <h2>
          <ShieldCheck />
          Power limit
        </h2>
        <button className="alert-link" onClick={() => n.setPanel("limit")}>
          Edit limit
        </button>
      </div>
      <div className="limit-line" data-warn={loadZone !== "normal"}>
        <span>{configured ? zoneName[loadZone] : "Waiting for setup"}</span>
        <b>
          {configured ? watts(totalPowerW) : "—"} / {watts(maxCapacityW)}
        </b>
      </div>
      <div
        className="level-track"
        data-warn={loadZone !== "normal"}
        role="progressbar"
        aria-label="Capacity used"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.min(loadPct, 100)}
        aria-valuetext={configured ? loadPct + "%" : "No rated appliances"}
      >
        <i style={{ width: Math.min(loadPct, 100) + "%" }} />
      </div>
      {meter.isOverload && (
        <button className="alert-link" onClick={() => n.setPanel("review")}>
          Review load <ChevronRight size={16} />
        </button>
      )}
    </Card>
  );
}

function LimitEditor() {
  const { notifications: n, maxCapacityW, totalPowerW } = useVirtualMeter();
  const [input, setInput] = useState(String(maxCapacityW));
  const amount = Number(input);
  const ok = validLimit(amount);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (ok) {
          n.setLimit(amount);
          n.setPanel(null);
        }
      }}
    >
      <div className="alert-symbol">
        <SlidersHorizontal />
      </div>
      <h2 id="alert-title">Set power limit</h2>
      <p>
        Set the maximum combined load for your virtual appliances. Changes apply
        across this workspace.
      </p>
      <label htmlFor="watts-limit">Maximum power (W)</label>
      <input
        id="watts-limit"
        required
        type="number"
        min={1}
        max={100000}
        step={1}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        aria-invalid={!ok}
        aria-describedby="limit-hint"
      />
      <p id="limit-hint" className="limit-hint">
        {ok
          ? "Near limit starts at " +
            watts(Math.ceil(amount * 0.8)) +
            ". Overload starts above " +
            watts(amount) +
            "."
          : "Enter a whole number from 1 to 100,000."}
      </p>
      <div className="load-summary" data-warn={ok && totalPowerW > amount}>
        <span>Current virtual load</span>
        <b>{watts(totalPowerW)}</b>
      </div>
      <p>
        {n.temporary
          ? "Browser storage unavailable. This setting lasts for the session."
          : "Saved for your account in this browser."}{" "}
        No appliance will switch off automatically.
      </p>
      <footer>
        <button
          className="action"
          type="button"
          onClick={() => n.setPanel(null)}
        >
          Cancel
        </button>
        <button className="action primary" disabled={!ok}>
          Save limit
        </button>
      </footer>
    </form>
  );
}

function LoadReview() {
  const {
    appliances,
    notifications: n,
    totalPowerW,
    maxCapacityW,
    excessPowerW,
    runState,
    switchOff,
  } = useVirtualMeter();
  const active = appliances
    .filter((a) => a.status === "ON" && a.currentPowerW > 0)
    .sort((a, b) => b.currentPowerW - a.currentPowerW);
  return (
    <>
      <div className="alert-symbol" data-warn="true">
        <TriangleAlert />
      </div>
      <div className="alert-kicker">
        <Radio size={15} />
        Virtual meter · {runState}
      </div>
      <h2 id="alert-title">Power limit exceeded</h2>
      <div className="load-summary" data-warn="true">
        <div>
          <small>Current load</small>
          <strong>{watts(totalPowerW)}</strong>
        </div>
        <div>
          <small>Limit</small>
          <strong>{watts(maxCapacityW)}</strong>
        </div>
        <div>
          <small>Over by</small>
          <strong>{watts(excessPowerW)}</strong>
        </div>
      </div>
      <p>
        {active[0] && (
          <>
            The largest load is <b>{active[0].name}</b> at{" "}
            {watts(active[0].currentPowerW)}.{" "}
          </>
        )}
        Reduce the combined load by at least {watts(excessPowerW)} to return to
        the limit.
      </p>
      <div className="load-list">
        {active.map((a) => (
          <div className="contributor" key={a.appliance_id}>
            <ApplianceIcon
              iconKey={CATALOGUE_BY_ID.get(a.appliance_id)!.iconKey}
              className="size-5"
            />
            <div>
              <b>{a.name}</b>
              <small>
                {watts(a.currentPowerW)} ·{" "}
                {Math.round((a.currentPowerW * 100) / totalPowerW)}% of load
              </small>
            </div>
            <button
              aria-label={"Switch off " + a.name}
              onClick={() => switchOff(a.appliance_id)}
            >
              <Power size={15} />
              Switch off
            </button>
          </div>
        ))}
      </div>
      <p>These controls affect virtual appliances only.</p>
      <footer>
        <button className="action" onClick={() => n.dismiss(true)}>
          <Clock3 />
          Snooze 10 min
        </button>
        <button className="action primary" onClick={() => n.dismiss(false)}>
          Acknowledge
        </button>
      </footer>
    </>
  );
}

function Inbox() {
  const { notifications: n, isOverload } = useVirtualMeter();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const unread = n.alerts.filter((a) => !a.read);
  return (
    <>
      <div className="alert-symbol">
        <Bell />
      </div>
      <h2 id="alert-title">Notifications</h2>
      {isOverload && (
        <button className="review-strip" onClick={() => n.setPanel("review")}>
          <TriangleAlert size={18} />
          Review overload
          <ChevronRight size={16} />
        </button>
      )}
      {n.until > 0 && (
        <div className="alert-row">
          <span>Muted until {clock(n.until)}</span>
          <button className="alert-link" onClick={() => n.resume()}>
            Resume alerts
          </button>
        </div>
      )}
      <div className="notice-tabs">
        <button aria-pressed={!unreadOnly} onClick={() => setUnreadOnly(false)}>
          All
        </button>
        <button aria-pressed={unreadOnly} onClick={() => setUnreadOnly(true)}>
          Unread ({unread.length})
        </button>
        <button
          className="alert-link"
          disabled={!unread.length}
          onClick={() => n.mark()}
        >
          <CheckCheck size={16} />
          Mark all read
        </button>
      </div>
      {unreadOnly && !unread.length ? (
        <p>All caught up.</p>
      ) : (
        <NoticeList items={unreadOnly ? unread : n.alerts} />
      )}
      <p>
        {n.temporary
          ? "History is available for this session only."
          : "The latest 50 alerts are saved in this browser."}
      </p>
    </>
  );
}

function Modal({ mode }: { mode: "review" | "limit" | "inbox" }) {
  const ref = useRef<HTMLDialogElement>(null);
  const { notifications: n } = useVirtualMeter();
  function close() {
    if (mode === "review") n.dismiss(false);
    else n.setPanel(null);
  }
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return createPortal(
    <dialog
      ref={ref}
      className={"alerts-panel " + mode}
      aria-labelledby="alert-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <button
        className="close-panel"
        aria-label={
          mode === "review" ? "Acknowledge and close" : "Close " + mode
        }
        onClick={close}
      >
        <X size={19} />
      </button>
      {mode === "review" ? (
        <LoadReview />
      ) : mode === "limit" ? (
        <LimitEditor />
      ) : (
        <Inbox />
      )}
    </dialog>,
    document.body,
  );
}

export function AlertCenter() {
  const { notifications: n, isOverload, excessPowerW } = useVirtualMeter();
  const unread = n.alerts.filter((a) => !a.read).length;
  const Icon = n.until ? BellOff : Bell;
  const mode =
    n.panel === "review" && !isOverload
      ? null
      : (n.panel ?? (n.automatic ? "review" : null));
  useEffect(() => {
    if (!isOverload && n.panel === "review") n.setPanel(null);
  }, [isOverload, n.panel, n.setPanel]);
  return (
    <>
      <button
        className="alerts-bell"
        aria-label={"Notifications, " + unread + " unread"}
        onClick={() => n.setPanel("inbox")}
      >
        <Icon />
        {unread > 0 && <span>{unread}</span>}
      </button>
      <span className="sr-only" aria-live="polite">
        {n.alerts[0]?.message}
      </span>
      {mode && <Modal mode={mode} key={mode} />}
      {createPortal(
        <div className="limit-banner">
          {n.temporary && (
            <div role="status">
              Limits and alerts are session-only. Browser storage unavailable.
            </div>
          )}
          {isOverload && !mode && (n.until > 0 || n.acknowledged) && (
            <button onClick={() => n.setPanel("review")}>
              <TriangleAlert size={17} />
              {watts(excessPowerW)} over limit · Review{" "}
              {n.until > 0 ? "· Snoozed until " + clock(n.until) : ""}
              <ChevronRight size={16} />
            </button>
          )}
        </div>,
        document.body,
      )}
    </>
  );
}
