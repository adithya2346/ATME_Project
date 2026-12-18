import React, { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Loader2, RefreshCw, ShieldAlert } from "lucide-react";
import { type AuthSession, api } from "./lib/api";
import { type PageKey } from "./lib/navigation";
import { pushRoute, readCurrentRoute } from "./lib/router";
import { scrubLegacySessionStorage, sessionFromMe } from "./lib/session";
import { useWorkspaceData } from "./hooks/useWorkspaceData";
import { AppShell } from "./components/AppShell";
import { AuthScreen } from "./components/AuthScreen";
import { Skeleton } from "./components/EnergyKit";
import OnboardingWizard from "./components/OnboardingWizard";
import { RootErrorBoundary } from "./components/RootErrorBoundary";
import { LocationWeatherProvider } from "./context/LocationWeatherContext";
import { VirtualMeterProvider } from "./context/VirtualMeterContext";

const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const VirtualSmartMeterPage = lazy(() => import("./pages/VirtualSmartMeterPage"));
const EnergyIntelligencePage = lazy(() => import("./pages/EnergyIntelligencePage"));
const ConsumptionPage = lazy(() => import("./pages/ConsumptionPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const ForecastPage = lazy(() => import("./pages/ForecastPage"));
const BuildingsAndMetersPage = lazy(() => import("./pages/BuildingsAndMetersPage"));
const LiveReplayPage = lazy(() => import("./pages/LiveReplayPage"));
const InsightsPage = lazy(() => import("./pages/InsightsPage"));
const AppliancesPage = lazy(() => import("./pages/AppliancesPage"));
const MyAppliancesPage = lazy(() => import("./pages/MyAppliancesPage"));
const ModelsPage = lazy(() => import("./pages/ModelsPage"));
const LocationWeatherCard = lazy(() => import("./components/LocationWeatherCard"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

export type { PageKey };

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

  const MeterScope = session ? VirtualMeterProvider : React.Fragment;
  return (
    <RootErrorBoundary>
      <LocationWeatherProvider token={session?.token ?? null}>
        <MeterScope {...(session ? {accountScope: session.user.org_id+":"+session.user.id} : {})} key={session?.token ?? "guest"}>
          <Workspace
            key={session ? `${session.user.org_id}:${session.user.id}:${session.token}` : "signed-out"}
            session={session}
            sessionChecked={sessionChecked}
            setSession={setSession}
          />
        </MeterScope>
      </LocationWeatherProvider>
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
  const [showOnboarding, setShowOnboarding] = useState(false);

  const handleLogout = useCallback(async () => {
    if (session?.token) {
      await api.logout(session.token).catch(() => {});
    }
    scrubLegacySessionStorage();
    setSession(null);
    pushRoute("overview", { replace: true });
  }, [session?.token, setSession]);

  const handleSessionExpired = useCallback(() => {
    scrubLegacySessionStorage();
    setSession(null);
  }, [setSession]);

  useEffect(() => {
    if (!session) return;
    window.addEventListener("energix:expired", handleSessionExpired);
    return () => window.removeEventListener("energix:expired", handleSessionExpired);
  }, [session, handleSessionExpired]);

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
          <Skeleton label="Verifying session"/>
        </div>
      );
    }
    return <AuthScreen dbStatus={ws.dbStatus} globalError={ws.globalError} onAuthenticated={setSession} />;
  }

  return (
    <AppShell
      session={session}
      page={page}
      invalidRouteNotice={invalidRouteNotice}
      buildings={ws.buildings}
      selectedBid={selectedBid}
      selectedBuilding={selectedBuilding}
      dbStatus={ws.dbStatus}
      showOnboarding={showOnboarding}
      onSelectBuilding={(nextBid) => {
        setSelectedBid(nextBid);
        pushRoute(page, { buildingId: nextBid, jobId: energyJobId });
      }}
      onNavigate={(nextPage) => navigate(nextPage)}
      onToggleOnboarding={() => setShowOnboarding((v) => !v)}
      onLogout={() => void handleLogout()}
    >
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
              onClick={() => void ws.retryAll()}
              className="rounded-lg border border-hairline px-2.5 py-1 text-foreground hover:border-glow/40"
            >
              Retry Sync
            </button>
          </div>
        )}

        {ws.buildingWarnings.length > 0 && !ws.globalError && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber/40 bg-amber/10 px-4 py-2.5 text-xs text-amber">
            <span>Partial building data error: {ws.buildingWarnings.join(" · ")}</span>
            <button
              type="button"
              onClick={() => void ws.refreshSelectedBuilding()}
              className="rounded-lg border border-hairline bg-background px-2.5 py-1 text-foreground hover:border-glow/40"
            >
              Retry Load
            </button>
          </div>
        )}

        {ws.loadingBuilding && (
          <div
            role="status"
            aria-live="polite"
            className="fixed bottom-4 right-4 z-40 pointer-events-none flex items-center gap-2 rounded-2xl border border-hairline bg-card/95 px-4 py-2.5 text-xs text-muted-foreground shadow-sm"
          >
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
              onNavigate={navigate}
              selectedBuilding={selectedBuilding}
              readings={ws.readings}
              forecast={ws.forecast}
              histMetrics={ws.histMetrics}
              loadingForecast={ws.loadingForecast}
              forecastMsg={ws.forecastMsg}
              onGenerateForecast={() =>
                void ws.runForecast(
                  ws.readings.length > 0 && ws.readings.every((r) => r.provenance_class === "historical_data")
                    ? { mode: "historical" }
                    : {}
                )
              }
              onOpenBuildings={() => navigate("buildings")}
              onOpenOptimization={() => navigate("optimization")}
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
          {page === "replay" && <LiveReplayPage token={session.token} userRole={session.user.role} />}
          {page === "virtual-smart-meter" && <VirtualSmartMeterPage onManage={()=>navigate("myAppliances")} />}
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
          {page === "myAppliances" && <MyAppliancesPage openMeter={()=>navigate("virtual-smart-meter")} />}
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
            <>
              <LocationWeatherCard selectedBuildingLabel={selectedBuilding?.display_name} />
            <SettingsPage
              token={session.token}
              user={session.user}
              selectedBuilding={selectedBuilding}
              tariffs={ws.tariffs}
              onRefreshAll={ws.refreshOrgLists}
            />
            </>
          )}
        </Suspense>
    </AppShell>
  );
}
