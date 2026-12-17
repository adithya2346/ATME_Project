import React, { useEffect, useState } from "react";
import { Building2, ChevronRight, Compass, LogOut, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import type { AuthSession, V1Building } from "../lib/api";
import { NAV_GROUPS, type PageKey } from "../lib/navigation";
import { Backdrop, LogoMark, StatusBadge } from "./EnergixBrand";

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
  selectedBuilding,
  dbStatus,
  showOnboarding,
  onSelectBuilding,
  onNavigate,
  onToggleOnboarding,
  onLogout,
  children,
}: AppShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  const activeGroup = NAV_GROUPS.find((g) => g.items.some((i) => i.key === page));
  const activeItem = activeGroup?.items.find((i) => i.key === page);
  const isDbOk = dbStatus.startsWith("postgresql: ok");
  const isDegraded = dbStatus.includes("degraded") || dbStatus.includes("scheduler off");

  const renderNavItems = (closeDrawer?: () => void, compact = false) =>
    NAV_GROUPS.map((grp) => (
      <div key={grp.group} className="space-y-1">
        {!compact && (
          <div className="px-2.5 pt-2 pb-0.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
            {grp.group}
          </div>
        )}
        <div className="space-y-0.5">
          {grp.items.map((item) => {
            const active = page === item.key && !invalidRouteNotice;
            return (
              <button
                key={item.key}
                type="button"
                title={compact ? item.label : undefined}
                aria-label={compact ? item.label : undefined}
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  onNavigate(item.key);
                  closeDrawer?.();
                }}
                className={`min-h-[36px] w-full flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-xs text-left transition ${
                  active
                    ? "bg-glow/15 text-glow border border-glow/40 font-semibold"
                    : "border border-transparent text-muted-foreground hover:text-foreground hover:bg-surface"
                }`}
              >
                <span className="shrink-0">{item.icon}</span>
                {!compact && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </div>
      </div>
    ));

  return (
    <div className="min-h-screen bg-background text-foreground relative flex flex-col">
      <Backdrop />
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-lg focus:bg-glow focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-black"
      >
        Skip to main content
      </a>

      <header className="sticky top-0 z-30 border-b border-hairline bg-background/80 backdrop-blur-xl">
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 sm:px-5 py-2.5">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={mobileOpen}
              className="lg:hidden min-h-[40px] min-w-[40px] inline-flex items-center justify-center rounded-full glass-pill text-foreground"
            >
              <Menu className="size-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => setCollapsed((v) => !v)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-expanded={!collapsed}
              className="hidden lg:inline-flex min-h-[34px] min-w-[34px] items-center justify-center rounded-full glass-pill text-muted-foreground hover:text-foreground"
            >
              {collapsed ? (
                <PanelLeftOpen className="size-4" aria-hidden="true" />
              ) : (
                <PanelLeftClose className="size-4" aria-hidden="true" />
              )}
            </button>
            <LogoMark className="size-6 shrink-0" />
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-sm font-semibold tracking-tight">
                <span>
                  ENERGIX <span className="text-glow">AI</span>
                </span>
                {activeGroup && activeItem && (
                  <span className="hidden md:inline-flex items-center gap-1 text-xs font-normal text-muted-foreground">
                    <ChevronRight className="size-3" aria-hidden="true" />
                    <span>{activeGroup.group}</span>
                    <ChevronRight className="size-3" aria-hidden="true" />
                    <span className="text-foreground">{activeItem.label}</span>
                    {selectedBuilding && (
                      <>
                        <ChevronRight className="size-3" aria-hidden="true" />
                        <span className="truncate max-w-[160px] text-glow">{selectedBuilding.display_name}</span>
                      </>
                    )}
                  </span>
                )}
              </div>
              <div className="text-[11px] text-muted-foreground hidden sm:block truncate">
                {session.user.full_name} ({session.user.role})
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {buildings.length > 0 && (
              <div className="glass-pill flex min-h-[36px] items-center gap-2 rounded-full pl-3 pr-2.5 transition-colors hover:border-glow/40">
                <Building2 className="size-3.5 shrink-0 text-glow" aria-hidden="true" />
                <select
                  aria-label="Active facility"
                  value={selectedBid}
                  onChange={(e) => onSelectBuilding(e.target.value)}
                  className="max-w-[190px] bg-transparent py-1 text-xs text-foreground outline-none"
                >
                  {buildings.map((b) => (
                    <option key={b.building_id} value={b.building_id} className="bg-card text-foreground">
                      {b.display_name} ({b.building_category})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              type="button"
              aria-pressed={showOnboarding}
              onClick={onToggleOnboarding}
              className="glass-pill min-h-[36px] inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs text-muted-foreground transition-colors hover:border-glow/40 hover:text-foreground"
            >
              <Compass className="size-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Guide</span>
            </button>
            <StatusBadge
              tone={isDbOk && !isDegraded ? "glow" : "signal"}
              label={isDbOk ? (isDegraded ? "Scheduler Off" : "PostgreSQL") : isDegraded ? "DB Degraded (Scheduler Off)" : "Offline"}
            />
            <button
              type="button"
              onClick={onLogout}
              aria-label="Sign out"
              className="glass-pill min-h-[36px] inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs transition-colors hover:border-destructive/40"
            >
              <LogOut className="size-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Sign Out</span>
            </button>
          </div>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        <aside
          aria-label="Primary sidebar navigation"
          className={`hidden lg:flex flex-col shrink-0 border-r border-hairline bg-card/70 p-2.5 transition-all ${
            collapsed ? "w-16" : "w-56"
          }`}
        >
          <nav aria-label="Primary navigation" className="space-y-2 overflow-y-auto">
            {renderNavItems(undefined, collapsed)}
          </nav>
        </aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden flex">
            <div className="fixed inset-0 bg-black/60" onClick={() => setMobileOpen(false)} aria-hidden="true" />
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Mobile navigation"
              className="relative z-10 w-64 max-w-[80vw] bg-card border-r border-hairline p-4 flex flex-col gap-3 overflow-y-auto"
            >
              <div className="flex items-center justify-between border-b border-hairline pb-2.5">
                <div className="flex items-center gap-2 font-semibold text-sm">
                  <LogoMark className="size-5" /> ENERGIX AI
                </div>
                <button
                  type="button"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close navigation menu"
                  className="min-h-[36px] min-w-[36px] inline-flex items-center justify-center rounded-lg border border-hairline text-muted-foreground hover:text-foreground"
                >
                  <X className="size-4" aria-hidden="true" />
                </button>
              </div>
              <nav aria-label="Mobile sidebar links" className="space-y-2">
                {renderNavItems(() => setMobileOpen(false), false)}
              </nav>
            </div>
          </div>
        )}

        <main id="main-content" className="flex-1 min-w-0 px-4 sm:px-6 py-5">
          <div className="mx-auto max-w-6xl space-y-5">{children}</div>
        </main>
      </div>
    </div>
  );
}
