import React, { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Compass, LogOut, ShieldAlert } from "lucide-react";
import {
  AnomalyItem,
  AuthSession,
  ForecastResponse,
  ReadingPoint,
  RecommendationResponse,
  V1Building,
  api,
} from "./lib/api";
import { ALL_NAV, type PageKey } from "./lib/navigation";
import { pushRoute, readCurrentRoute } from "./lib/router";
import { scrubLegacySessionStorage, sessionFromMe } from "./lib/session";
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
  const [dbStatus, setDbStatus] = useState("checking");
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [buildings, setBuildings] = useState<V1Building[]>([]);

  const [readings, setReadings] = useState<ReadingPoint[]>([]);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [forecastMsg, setForecastMsg] = useState<string | null>(null);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [personalization, setPersonalization] = useState<Record<string, unknown> | null>(null);
  const [industrial, setIndustrial] = useState<Record<string, unknown> | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyItem[]>([]);
  const [recs, setRecs] = useState<RecommendationResponse | null>(null);
  const [meters, setMeters] = useState<Array<Record<string, unknown>>>([]);
  const [datasets, setDatasets] = useState<Array<Record<string, unknown>>>([]);
  const [models, setModels] = useState<Array<Record<string, unknown>>>([]);
  const [tariffs, setTariffs] = useState<Array<Record<string, unknown>>>([]);
  const [histMetrics, setHistMetrics] = useState<{ mape: number; baseline_mape: number } | null>(null);
  const [nilmEligibility, setNilmEligibility] = useState<Record<string, unknown> | null>(null);
  const [nilmLatest, setNilmLatest] = useState<Record<string, unknown> | null>(null);
  const [nilmMetrics, setNilmMetrics] = useState<Record<string, unknown> | null>(null);
  const [appliances, setAppliances] = useState<Array<Record<string, unknown>>>([]);

  const selectedBuilding = buildings.find((b) => b.building_id === selectedBid);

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

  const handleLogout = async () => {
    if (session?.token) {
      await api.logout(session.token).catch(() => {});
    }
    scrubLegacySessionStorage();
    queryClient.clear();
    setSession(null);
    setBuildings([]);
    pushRoute("overview", { replace: true });
  };

  useEffect(() => {
    api
      .dbHealth()
      .then((h) => {
        setDbStatus(`${h.database}: ${h.status} (${h.buildings} buildings, ${h.readings} readings)`);
        setGlobalError(null);
      })
      .catch((e) => {
        setDbStatus("disconnected");
        setGlobalError((e as Error).message);
      });
    api.historicalMetrics().then(setHistMetrics).catch(() => setHistMetrics(null));
  }, []);

  const refreshOrgLists = async () => {
    if (!session?.token) return;
    const tok = session.token;
    try {
      const [bRes, mRes, dRes, modRes, tRes] = await Promise.all([
        api.listBuildings(tok),
        api.listMeters(tok),
        api.getDatasets(tok),
        api.getModels(tok),
        api.getTariffs(tok),
      ]);
      setBuildings(bRes.buildings);
      setMeters(mRes.meters);
      setDatasets(dRes.datasets);
      setModels(modRes.models);
      setTariffs(tRes.tariffs);
      if (bRes.buildings.length > 0 && !bRes.buildings.some((b) => b.building_id === selectedBid)) {
        const nextBid = bRes.buildings[0].building_id;
        setSelectedBid(nextBid);
        if (!invalidRouteNotice) {
          pushRoute(page, { buildingId: nextBid, jobId: energyJobId, replace: true });
        }
      }
      setGlobalError(null);
    } catch (e) {
      const err = e as { status?: number; message: string };
      if (err.status === 401) {
        void handleLogout();
      } else {
        setGlobalError(err.message);
      }
    }
  };

  const buildingReqSeq = useRef(0);

  const refreshSelectedBuilding = async () => {
    if (!session?.token || !selectedBid) return;
    const reqId = ++buildingReqSeq.current;
    const tok = session.token;
    setReadings([]);
    setForecast(null);
    setForecastMsg(null);
    setPersonalization(null);
    setIndustrial(null);
    setAnomalies([]);
    setRecs(null);
    setNilmEligibility(null);
    setNilmLatest(null);
    setAppliances([]);
    const [rRes, fcRes, pRes, iRes, aRes, recRes, nElig, nLat, nMet, appRes] = await Promise.allSettled([
      api.getReadings(tok, selectedBid, 168),
      api.latestForecast(tok, selectedBid),
      api.personalizationStatus(tok, selectedBid),
      api.industrialAnalytics(tok, selectedBid),
      api.getAnomalies(tok, selectedBid),
      api.getRecommendations(tok, selectedBid),
      api.nilmEligibility(tok, selectedBid),
      api.nilmLatest(tok, selectedBid),
      api.nilmMetrics(tok),
      api.listAppliances(tok, selectedBid),
    ]);
    if (buildingReqSeq.current !== reqId) return;
    if (rRes.status === "fulfilled") setReadings(rRes.value.readings);
    else setReadings([]);
    if (fcRes.status === "fulfilled") {
      setForecast(fcRes.value);
      setForecastMsg(null);
    } else {
      setForecast(null);
      setForecastMsg(fcRes.reason?.message || "No forecast generated yet.");
    }
    setPersonalization(pRes.status === "fulfilled" ? pRes.value : null);
    setIndustrial(iRes.status === "fulfilled" ? iRes.value : null);
    setAnomalies(aRes.status === "fulfilled" ? aRes.value.anomalies : []);
    setRecs(recRes.status === "fulfilled" ? recRes.value : null);
    setNilmEligibility(nElig.status === "fulfilled" ? nElig.value : null);
    setNilmLatest(nLat.status === "fulfilled" ? nLat.value : null);
    setNilmMetrics(nMet.status === "fulfilled" ? nMet.value : null);
    setAppliances(appRes.status === "fulfilled" ? appRes.value.appliances : []);
  };

  useEffect(() => {
    if (session?.token) void refreshOrgLists();
  }, [session?.token]);

  useEffect(() => {
    if (session?.token && selectedBid) void refreshSelectedBuilding();
  }, [session?.token, selectedBid]);

  const runForecast = async (
    options: { mode?: "live" | "historical" | "replay"; model_family?: "auto" | "lightgbm" | "xgboost" } = {}
  ) => {
    if (!session?.token || !selectedBid) return;
    setLoadingForecast(true);
    setForecastMsg(null);
    try {
      const res = await api.generateForecast(session.token, selectedBid, options);
      setForecast(res);
    } catch (e) {
      setForecastMsg((e as Error).message);
    } finally {
      setLoadingForecast(false);
    }
  };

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
    return <AuthScreen dbStatus={dbStatus} globalError={globalError} onAuthenticated={setSession} />;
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
            {buildings.length > 0 && (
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
                {buildings.map((b) => (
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
              tone={dbStatus.startsWith("postgresql: ok") ? "glow" : "signal"}
              label={dbStatus.startsWith("postgresql: ok") ? "PostgreSQL" : "Offline"}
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

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        {globalError && (
          <div role="alert" className="flex items-center gap-2 rounded-2xl border border-amber/40 bg-amber/10 px-4 py-3 text-xs text-amber">
            <ShieldAlert className="size-4 shrink-0" aria-hidden="true" />
            <span>{globalError}</span>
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
            hasBuildings={buildings.length > 0}
            historyHours={selectedBuilding?.history_hours ?? 0}
            hasForecast={Boolean(forecast?.points?.length)}
            onNavigate={(tab) => navigate(tab as PageKey)}
            onDismiss={() => setShowOnboarding(false)}
          />
        )}

        <Suspense fallback={<div className="glass-panel rounded-3xl p-6 text-xs text-muted-foreground">Loading workspace module…</div>}>
          {page === "overview" && (
            <OverviewPage
              selectedBuilding={selectedBuilding}
              readings={readings}
              forecast={forecast}
              histMetrics={histMetrics}
              loadingForecast={loadingForecast}
              onGenerateForecast={() => void runForecast({})}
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
              readings={readings}
              forecast={forecast}
              forecastMsg={forecastMsg}
              personalization={personalization}
              onRefreshBuilding={refreshSelectedBuilding}
              onGenerateForecast={runForecast}
            />
          )}
          {page === "buildings" && (
            <BuildingsAndMetersPage
              token={session.token}
              buildings={buildings}
              selectedBuilding={selectedBuilding}
              meters={meters}
              onSelectBuilding={(bid) => {
                setSelectedBid(bid);
                pushRoute(page, { buildingId: bid, jobId: energyJobId });
              }}
              onRefreshAll={refreshOrgLists}
            />
          )}
          {page === "replay" && <LiveReplayPage />}
          {(page === "anomalies" || page === "optimization" || page === "industrial") && (
            <InsightsPage
              token={session.token}
              section={page}
              selectedBuilding={selectedBuilding}
              anomalies={anomalies}
              recs={recs}
              industrial={industrial}
              onRefreshBuilding={refreshSelectedBuilding}
            />
          )}
          {page === "appliances" && (
            <AppliancesPage
              token={session.token}
              selectedBuilding={selectedBuilding}
              nilmEligibility={nilmEligibility}
              nilmLatest={nilmLatest}
              nilmMetrics={nilmMetrics}
              appliances={appliances}
              onRefreshBuilding={refreshSelectedBuilding}
            />
          )}
          {page === "models" && (
            <ModelsPage
              token={session.token}
              userRole={session.user.role}
              models={models}
              datasets={datasets}
              onRefreshAll={refreshOrgLists}
            />
          )}
          {page === "settings" && (
            <SettingsPage
              token={session.token}
              user={session.user}
              selectedBuilding={selectedBuilding}
              tariffs={tariffs}
              onRefreshAll={refreshOrgLists}
            />
          )}
        </Suspense>
      </main>
    </div>
  );
}
