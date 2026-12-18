import React, { useRef, useState } from "react";
import {
  Bell,
  ChevronDown,
  Compass,
  LogOut,
  Menu,
  Radio,
  X,
} from "lucide-react";
import { Identity } from "./EnergyKit";
import { useVirtualMeter } from "../context/VirtualMeterContext";
import { ALL_NAV, type PageKey } from "../lib/navigation";
import type { AuthSession, V1Building } from "../lib/api";

export interface AppShellProps {
  session: AuthSession;
  page: PageKey;
  invalidRouteNotice: string | null;
  buildings: V1Building[];
  selectedBid: string;
  selectedBuilding: V1Building | undefined;
  dbStatus: string;
  showOnboarding: boolean;
  onSelectBuilding: (bid: string) => void;
  onNavigate: (page: PageKey) => void;
  onToggleOnboarding: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export function AppShell({
  session,
  page,
  invalidRouteNotice,
  buildings,
  selectedBid,
  showOnboarding,
  onSelectBuilding,
  onNavigate,
  onToggleOnboarding,
  onLogout,
  children,
}: AppShellProps) {
  const drawer = useRef<HTMLDialogElement>(null);
  const inbox = useRef<HTMLDialogElement>(null);
  const [seen, setSeen] = useState<string[]>([]);
  const { alerts, connectionStatus, ticks } = useVirtualMeter();
  const last = ticks.at(-1);
  const unread = alerts.filter((a) => !seen.includes(a.id)).length;
  const main: PageKey[] = [
    "overview",
    "myAppliances",
    "virtual-smart-meter",
    "energy-intelligence",
    "reports",
    "settings",
  ];
  function link(key: PageKey) {
    const item = ALL_NAV.find((n) => n.key === key)!;
    return (
      <button
        key={key}
        aria-current={page === key && !invalidRouteNotice ? "page" : undefined}
        onClick={() => {
          drawer.current?.close();
          onNavigate(key);
          document.documentElement.scrollTop = 0;
        }}
      >
        {item.icon}
        {key === "energy-intelligence" ? "Energy Intelligence" : item.label}
      </button>
    );
  }
  const rail = (
    <>
      <Identity />
      <small>Smart Energy. Smarter Living.</small>
      <nav aria-label="Primary navigation">
        {main.map(link)}
        <details open={!main.includes(page)}>
          <summary>
            More tools <ChevronDown size={16} />
          </summary>
          {ALL_NAV.filter((n) => !main.includes(n.key)).map((n) => link(n.key))}
        </details>
      </nav>
      <footer>
        <span>{session.user.full_name.slice(0, 1).toUpperCase()}</span>
        <div>
          <b>{session.user.full_name}</b>
          <small>{session.user.email}</small>
        </div>
        <button aria-label="Sign out" onClick={onLogout}>
          <LogOut size={18} />
        </button>
      </footer>
    </>
  );
  return (
    <div className="workspace">
      <aside className="rail">{rail}</aside>
      <dialog className="drawer" ref={drawer} aria-label="Mobile navigation">
        <div className="rail">
          <button
            className="dismiss"
            aria-label="Close navigation menu"
            onClick={() => drawer.current?.close()}
          >
            <X />
          </button>
          {rail}
        </div>
      </dialog>
      <main id="main-content">
        <div className="toolstrip">
          <button
            className="menu-toggle"
            aria-label="Open navigation menu"
            onClick={() => drawer.current?.showModal()}
          >
            <Menu />
          </button>
          <div className="greeting">
            {page === "overview" || page === "myAppliances" || page === "virtual-smart-meter"
              ? "Welcome, " + session.user.full_name.split(" ")[0]
              : ALL_NAV.find((n) => n.key === page)?.label}
            <small>
              <Radio size={15} />
              Meter {connectionStatus}
              {last && " · " + new Date(last.timestamp).toLocaleTimeString()}
            </small>
          </div>
          {buildings.length > 0 && (
            <select
              aria-label="Active facility"
              value={selectedBid}
              onChange={(e) => onSelectBuilding(e.target.value)}
            >
              {buildings.map((b) => (
                <option value={b.building_id} key={b.building_id}>
                  {b.display_name}
                </option>
              ))}
            </select>
          )}
          <button
            title="Setup guide"
            aria-label="Setup guide"
            aria-pressed={showOnboarding}
            onClick={onToggleOnboarding}
          >
            <Compass />
          </button>
          <button
            aria-label={"Notifications, " + unread + " unread"}
            onClick={() => {
              setSeen(alerts.map((a) => a.id));
              inbox.current?.showModal();
            }}
          >
            <Bell />
            {unread > 0 && unread}
          </button>
        </div>
        <dialog ref={inbox} aria-label="Recent alerts" className="inbox">
          <button
            className="dismiss"
            aria-label="Close alerts"
            onClick={() => inbox.current?.close()}
          >
            <X />
          </button>
          <h2>Recent alerts</h2>
          {alerts.length === 0 ? (
            <p>No meter alerts this session.</p>
          ) : (
            alerts.map((a) => (
              <p key={a.id}>
                {new Date(a.timestamp).toLocaleString()} · {a.message}
              </p>
            ))
          )}
        </dialog>
        {children}
      </main>
    </div>
  );
}
