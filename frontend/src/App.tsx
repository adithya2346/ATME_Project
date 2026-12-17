import React, { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Compass, Loader2, LogOut, RefreshCw, ShieldAlert } from "lucide-react";
import { type AuthSession, api } from "./lib/api";
import { ALL_NAV, type PageKey } from "./lib/navigation";
import { pushRoute, readCurrentRoute } from "./lib/router";
import { scrubLegacySessionStorage, sessionFromMe } from "./lib/session";
import { useWorkspaceData } from "./hooks/useWorkspaceData";
import { AuthScreen } from "./components/AuthScreen";
import { Backdrop, LogoMark, StatusBadge } from "./components/EnergixBrand";
import OnboardingWizard from "./components/OnboardingWizard";
import { RootErrorBoundary } from "./components/RootErrorBoundary";
import { LocationWeatherProvider } from "./context/LocationWeatherContext";

const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const EnergyIntelligencePage = lazy(() => import("./pages/EnergyIntelligencePage"));
const ConsumptionPage = lazy(() => import("./pages/ConsumptionPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const ForecastPage = lazy(() => import("./pages/ForecastPage"));
const BuildingsAndMetersPage = lazy(() => import("./pages/BuildingsAndMetersPage"));
const LiveReplayPage = lazy(() => import("./pages/LiveReplayPage"));
const InsightsPage = lazy(() => import("./pages/InsightsPage"));
const AppliancesPage = lazy(() => import("./pages/AppliancesPage"));
const ModelsPage = lazy(() => import("./pages/ModelsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

export type { PageKey };

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
});

export default function App() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);

  useEffect(() => {
    scrubLegacySessionStorage();
    let active = true;
    api
      .me()
      .then((me) => {
        if (!active) return;
        setSession(sessionFromMe(me));
      })
      .catch(() => {
        if (!active) return;
        setSession(null);
      })
      .finally(() => {
        if (active) setSessionChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <RootErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <LocationWeatherProvider token={session?.token ?? null}>
          <Workspace
            key={session ? `${session.user.org_id}:${session.user.id}:${session.token}` : "signed-out"}
            session={session}
            sessionChecked={sessionChecked}
            setSession={setSession}
          />
        </LocationWeatherProvider>
      </QueryClientProvider>
    </RootErrorBoundary>
  );
}

function Workspace({
  session,
  sessionChecked,
  setSession,
}: {
  session: AuthSession | null;
  sessionChecked: boolean;
  setSession: React.Dispatch<React.SetStateAction<AuthSession | null>>;
}) {
  const initialRoute = readCurrentRoute();
  const [page, setPage] = useState<PageKey>(initialRoute.page);
  const [selectedBid, setSelectedBid] = useState(initialRoute.buildingId ?? "");
  const [energyJobId, setEnergyJobId] = useState<string | null>(initialRoute.jobId);
  const [invalidRouteNotice, setInvalidRouteNotice] = useState<string | null>(initialRoute.invalidPath);
  const [showOnboarding, setShowOnboarding] = useState(true);

  const handleLogout = useCallback(async () => {
    if (session?.token) {
      await api.logout(session.token).catch(() => {});
    }
    scrubLegacySessionStorage();
    queryClient.clear();
    setSession(null);
    pushRoute("overview", { replace: true });
  }, [session?.token, setSession]);

  const handleSessionExpired = useCallback(() => {
    scrubLegacySessionStorage();
    queryClient.clear();
    setSession(null);
  }, [setSession]);

  const handleSelectDefaultBuilding = useCallback(
    (nextBid: string) => {
      setSelectedBid(nextBid);
      if (!invalidRouteNotice) {
        pushRoute(page, { buildingId: nextBid, jobId: energyJobId, replace: true });
      }
    },
    [page, energyJobId, invalidRouteNotice]
  );

  const ws = useWorkspaceData({
    token: session?.token ?? null,
    selectedBid,
    onSelectDefaultBuilding: handleSelectDefaultBuilding,
    onSessionExpired: handleSessionExpired,
  });

  const selectedBuilding = ws.buildings.find((b) => b.building_id === selectedBid);

  const navigate = useCallback(
    (nextPage: PageKey, opts: { buildingId?: string; jobId?: string | null; replace?: boolean } = {}) => {
      const targetBid = opts.buildingId !== undefined ? opts.buildingId : selectedBid;
      const targetJob = nextPage === "energy-intelligence" ? (opts.jobId !== undefined ? opts.jobId : energyJobId) : null;
      const st = pushRoute(nextPage, {
        buildingId: targetBid || null,
        jobId: targetJob,
        replace: opts.replace,
      });
      setPage(st.page);
      setInvalidRouteNotice(null);
      if (opts.jobId !== undefined) setEnergyJobId(opts.jobId);
    },
    [selectedBid, energyJobId]
  );

  useEffect(() => {
    const onPopState = () => {
      const r = readCurrentRoute();
      setPage(r.page);
      setInvalidRouteNotice(r.invalidPath);
      if (r.buildingId !== null) setSelectedBid(r.buildingId);
      setEnergyJobId(r.jobId);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  if (!session) {
    if (!sessionChecked) {
      return (
        <div className="min-h-screen bg-background text-foreground relative flex items-center justify-center px-4">
          <Backdrop />
          <div role="status" className="glass-panel rounded-2xl px-5 py-4 text-xs text-muted-foreground">
            Verifying session…
          </div>
        </div>
      );
    }
    return <AuthScreen dbStatus={ws.dbStatus} globalError={ws.globalError} onAuthenticated={setSession} />;
  }

  return (
    <div className="min-h-screen bg-background text-foreground relative">
      <Backdrop />
      <header className="sticky top-0 z-20 border-b border-hairline bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <LogoMark />
            <div>
              <span className="text-sm font-semibold tracking-tight">ENERGIX AI 4.0</span>
              <span className="ml-2 text-xs text-muted-foreground hidden sm:inline">
                · {session.user.full_name} ({session.user.role})
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {ws.buildings.length > 0 && (
              <select
                aria-label="Active facility"
                value={selectedBid}
                onChange={(e) => {
                  const nextBid = e.target.value;
                  setSelectedBid(nextBid);
                  pushRoute(page, { buildingId: nextBid, jobId: energyJobId });
                }}
                className="rounded-xl border border-hairline bg-card px-3 py-1.5 text-xs"
              >
                {ws.buildings.map((b) => (
                  <option key={b.building_id} value={b.building_id}>
                    {b.display_name} ({b.building_category})
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setShowOnboarding((v) => !v)}
              className="inline-flex items-center gap-1 rounded-xl border border-hairline px-2.5 py-1.5 text-xs text-muted-foreground hover:text-foreground"
            >
              <Compass className="size-3.5" aria-hidden="true" /> Guide
            </button>
            <StatusBadge
              tone={ws.dbStatus.startsWith("postgresql: ok") ? "glow" : "signal"}
              label={ws.dbStatus.startsWith("postgresql: ok") ? "PostgreSQL" : "Offline"}
            />
            <button
              type="button"
              onClick={() => void handleLogout()}
              aria-label="Sign out"
              className="inline-flex items-center gap-1 rounded-xl border border-hairline px-2.5 py-1.5 text-xs hover:border-destructive/40"
            >
              <LogOut className="size-3.5" aria-hidden="true" /> Sign Out
            </button>
          </div>
        </div>

        <nav aria-label="Primary navigation" className="mx-auto flex max-w-7xl gap-1.5 overflow-x-auto px-4 pb-3">
          {ALL_NAV.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-current={page === item.key && !invalidRouteNotice ? "page" : undefined}
              onClick={() => navigate(item.key)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs transition ${
                page === item.key && !invalidRouteNotice
                  ? "bg-glow/15 text-glow border border-glow/40 font-semibold"
                  : "border border-transparent text-muted-foreground hover:text-foreground hover:bg-card"
              }`}
            >
              {item.icon} {item.label}
            </button>
          ))}
        </nav>
      </header>

      <main id="main-content" className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        {ws.globalError && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber/40 bg-amber/10 px-4 py-3 text-xs text-amber">
            <span className="flex items-center gap-2">
              <ShieldAlert className="size-4 shrink-0" aria-hidden="true" />
              <span>{ws.globalError}</span>
            </span>
            <button
              type="button"
              onClick={() => void ws.retryAll()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-hairline bg-background px-3 py-1.5 text-foreground hover:border-glow/40"
            >
              <RefreshCw className="size-3.5" aria-hidden="true" /> Retry Connection
            </button>
          </div>
        )}

        {ws.partialWarnings.length > 0 && !ws.globalError && (
          <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-hairline bg-card/70 px-4 py-2.5 text-xs text-muted-foreground">
            <span>Partial workspace sync: {ws.partialWarnings.join(" · ")}</span>
            <button
              type="button"
              onClick={() => void ws.refreshOrgLists()}
              className="rounded-lg border border-hairline px-2.5 py-1 text-foreground hover:border-glow/40"
            >
              Retry Sync
            </button>
          </div>
        )}

        {ws.loadingBuilding && (
          <div role="status" aria-live="polite" className="flex items-center gap-2 rounded-2xl border border-hairline bg-card/60 px-4 py-2.5 text-xs text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin text-glow" aria-hidden="true" />
            <span>Loading telemetry, forecasts &amp; appliance state for {selectedBuilding?.display_name || selectedBid}…</span>
          </div>
        )}

        {invalidRouteNotice && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber/40 bg-amber/10 px-4 py-3 text-xs">
            <span className="text-amber">Route &ldquo;{invalidRouteNotice}&rdquo; was not found.</span>
            <button
              type="button"
              onClick={() => navigate("overview", { replace: true })}
              className="rounded-xl border border-hairline bg-background px-3 py-1.5 text-foreground hover:border-glow/40"
            >
              Go to Overview
            </button>
          </div>
        )}

        {showOnboarding && (
          <OnboardingWizard
            hasBuildings={ws.buildings.length > 0}
            historyHours={selectedBuilding?.history_hours ?? 0}
            hasForecast={Boolean(ws.forecast?.points?.length)}
            onNavigate={(tab) => navigate(tab as PageKey)}
            onDismiss={() => setShowOnboarding(false)}
          />
        )}

        <Suspense fallback={<div className="glass-panel rounded-3xl p-6 text-xs text-muted-foreground">Loading workspace module…</div>}>
          {page === "overview" && (
            <OverviewPage
              selectedBuilding={selectedBuilding}
              readings={ws.readings}
              forecast={ws.forecast}
              histMetrics={ws.histMetrics}
              loadingForecast={ws.loadingForecast}
              onGenerateForecast={() => void ws.runForecast({})}
              onOpenBuildings={() => navigate("buildings")}
            />
          )}
          {page === "energy-intelligence" && (
            <EnergyIntelligencePage
              token={session.token}
              defaultFullName={session.user.full_name}
              defaultEmail={session.user.email}
              initialJobId={energyJobId}
              onJobIdChange={(jid) => {
                setEnergyJobId(jid);
                pushRoute("energy-intelligence", { buildingId: selectedBid || null, jobId: jid, replace: true });
              }}
            />
          )}
          {page === "consumption" && <ConsumptionPage token={session.token} buildingId={selectedBid} />}
          {page === "reports" && <ReportsPage token={session.token} buildingId={selectedBid} />}
          {page === "forecasting" && (
            <ForecastPage
              token={session.token}
              selectedBuilding={selectedBuilding}
              readings={ws.readings}
              forecast={ws.forecast}
              forecastMsg={ws.forecastMsg}
              personalization={ws.personalization}
              onRefreshBuilding={ws.refreshSelectedBuilding}
              onGenerateForecast={ws.runForecast}
            />
          )}
          {page === "buildings" && (
            <BuildingsAndMetersPage
              token={session.token}
              buildings={ws.buildings}
              selectedBuilding={selectedBuilding}
              meters={ws.meters}
              onSelectBuilding={(bid) => {
                setSelectedBid(bid);
                pushRoute(page, { buildingId: bid, jobId: energyJobId });
              }}
              onRefreshAll={ws.refreshOrgLists}
            />
          )}
          {page === "replay" && <LiveReplayPage />}
          {(page === "anomalies" || page === "optimization" || page === "industrial") && (
            <InsightsPage
              token={session.token}
              section={page}
              selectedBuilding={selectedBuilding}
              anomalies={ws.anomalies}
              recs={ws.recs}
              industrial={ws.industrial}
              onRefreshBuilding={ws.refreshSelectedBuilding}
            />
          )}
          {page === "appliances" && (
            <AppliancesPage
              token={session.token}
              selectedBuilding={selectedBuilding}
              nilmEligibility={ws.nilmEligibility}
              nilmLatest={ws.nilmLatest}
              nilmMetrics={ws.nilmMetrics}
              appliances={ws.appliances}
              onRefreshBuilding={ws.refreshSelectedBuilding}
            />
          )}
          {page === "models" && (
            <ModelsPage
              token={session.token}
              userRole={session.user.role}
              models={ws.models}
              datasets={ws.datasets}
              onRefreshAll={ws.refreshOrgLists}
            />
          )}
          {page === "settings" && (
            <SettingsPage
              token={session.token}
              user={session.user}
              selectedBuilding={selectedBuilding}
              tariffs={ws.tariffs}
              onRefreshAll={ws.refreshOrgLists}
            />
          )}
        </Suspense>
      </main>
    </div>
  );
}
