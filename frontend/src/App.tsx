import React, { lazy, Suspense, useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  AlertTriangle,
  BarChart3,
  Building2,
  Compass,
  Cpu,
  Database,
  Factory,
  FileText,
  LayoutDashboard,
  LogOut,
  Radio,
  Settings,
  ShieldAlert,
  Zap,
} from "lucide-react";
import {
  AnomalyItem,
  AuthSession,
  ForecastResponse,
  ReadingPoint,
  RecommendationResponse,
  V1Building,
  api,
  cookieSessionKey,
} from "./lib/api";
import { scrubLegacySessionStorage, sessionFromMe } from "./lib/session";
import { Backdrop, LogoMark, StatusBadge } from "./components/EnergixBrand";
import OnboardingWizard from "./components/OnboardingWizard";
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

export type PageKey =
  | "overview"
  | "energy-intelligence"
  | "consumption"
  | "forecasting"
  | "optimization"
  | "appliances"
  | "anomalies"
  | "industrial"
  | "buildings"
  | "replay"
  | "reports"
  | "models"
  | "settings";

const NAV_GROUPS: Array<{ group: string; items: Array<{ key: PageKey; label: string; icon: React.ReactNode }> }> = [
  {
    group: "Energy",
    items: [
      { key: "overview", label: "Overview", icon: <LayoutDashboard className="size-3.5" /> },
      { key: "consumption", label: "Consumption", icon: <BarChart3 className="size-3.5" /> },
      { key: "reports", label: "Reports", icon: <FileText className="size-3.5" /> },
    ],
  },
  {
    group: "Intelligence",
    items: [
      { key: "energy-intelligence", label: "AI Energy Intelligence", icon: <Compass className="size-3.5" /> },
      { key: "forecasting", label: "Forecasting", icon: <BarChart3 className="size-3.5" /> },
      { key: "optimization", label: "Savings", icon: <Zap className="size-3.5" /> },
      { key: "anomalies", label: "Anomalies", icon: <AlertTriangle className="size-3.5" /> },
      { key: "appliances", label: "Circuit NILM", icon: <Cpu className="size-3.5" /> },
      { key: "industrial", label: "Industrial", icon: <Factory className="size-3.5" /> },
    ],
  },
  {
    group: "Operations",
    items: [
      { key: "buildings", label: "Buildings & Import", icon: <Building2 className="size-3.5" /> },
      { key: "replay", label: "Live & Replay", icon: <Radio className="size-3.5" /> },
    ],
  },
  {
    group: "Admin",
    items: [
      { key: "models", label: "Models & Data", icon: <Database className="size-3.5" /> },
      { key: "settings", label: "Settings", icon: <Settings className="size-3.5" /> },
    ],
  },
];

const ALL_NAV = NAV_GROUPS.flatMap((g) => g.items);

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
});

class RootErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-background text-foreground flex items-center justify-center p-6">
          <div role="alert" className="glass-panel max-w-md rounded-3xl p-6 space-y-3 text-xs">
            <h1 className="text-base font-semibold text-destructive">Workspace Rendering Error</h1>
            <p className="text-muted-foreground">{this.state.error.message}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-xl bg-glow px-4 py-2 font-semibold text-black"
            >
              Reload Application
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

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
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [page, setPage] = useState<PageKey>("overview");
  const [showOnboarding, setShowOnboarding] = useState(true);
  const [dbStatus, setDbStatus] = useState("checking");
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [buildings, setBuildings] = useState<V1Building[]>([]);
  const [selectedBid, setSelectedBid] = useState("");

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

  const handleLogout = async () => {
    if (session?.token) {
      await api.logout(session.token).catch(() => {});
    }
    scrubLegacySessionStorage();
    queryClient.clear();
    setSession(null);
    setBuildings([]);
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
        setSelectedBid(bRes.buildings[0].building_id);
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

  const runForecast = async (options: { mode?: "live" | "historical" | "replay"; model_family?: "auto" | "lightgbm" | "xgboost" } = {}) => {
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
    return (
      <div className="min-h-screen bg-background text-foreground relative">
        <Backdrop />
        <main className="mx-auto flex min-h-screen max-w-5xl items-center justify-center px-4 py-12">
          <div className="glass-panel w-full max-w-md rounded-3xl p-8 space-y-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <LogoMark />
                <div>
                  <h1 className="text-lg font-semibold tracking-tight">ENERGIX AI 4.0</h1>
                  <p className="text-xs text-muted-foreground">Universal Energy Intelligence &amp; NILM</p>
                </div>
              </div>
              <StatusBadge tone={dbStatus.startsWith("postgresql: ok") ? "glow" : "signal"} label={dbStatus.startsWith("postgresql: ok") ? "PostgreSQL Ready" : "Check Backend"} />
            </div>

            {globalError && (
              <div role="alert" className="rounded-xl border border-amber/30 bg-amber/10 px-3 py-2 text-xs text-amber">
                {globalError}
              </div>
            )}

            <div className="flex rounded-xl border border-hairline p-1 text-xs">
              <button type="button" onClick={() => setAuthMode("login")} className={`flex-1 rounded-lg py-1.5 font-medium ${authMode === "login" ? "bg-glow text-black" : "text-muted-foreground"}`}>
                Sign In
              </button>
              <button type="button" onClick={() => setAuthMode("register")} className={`flex-1 rounded-lg py-1.5 font-medium ${authMode === "register" ? "bg-glow text-black" : "text-muted-foreground"}`}>
                Create Organization
              </button>
            </div>

            <form
              className="space-y-3"
              onSubmit={async (e) => {
                e.preventDefault();
                setAuthError(null);
                try {
                  const res =
                    authMode === "login"
                      ? await api.login(email.trim(), password)
                      : await api.register({ email: email.trim(), password, full_name: fullName.trim(), organization_name: orgName.trim() });
                  const next: AuthSession = { token: cookieSessionKey(res.user), user: res.user };
                  scrubLegacySessionStorage();
                  setSession(next);
                } catch (ex) {
                  setAuthError((ex as Error).message);
                }
              }}
            >
              {authMode === "register" && (
                <>
                  <input required placeholder="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm" />
                  <input required placeholder="Organization name" value={orgName} onChange={(e) => setOrgName(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm" />
                </>
              )}
              <input required type="email" placeholder="Work email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm" />
              <input required type="password" minLength={8} placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm" />
              {authError && <p role="alert" className="text-xs text-destructive">{authError}</p>}
              <button type="submit" className="w-full rounded-xl bg-glow py-2.5 text-sm font-semibold text-black hover:opacity-90">
                Access Live Platform
              </button>
            </form>
          </div>
        </main>
      </div>
    );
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
              <span className="ml-2 text-xs text-muted-foreground hidden sm:inline">· {session.user.full_name} ({session.user.role})</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {buildings.length > 0 && (
              <select
                aria-label="Active facility"
                value={selectedBid}
                onChange={(e) => setSelectedBid(e.target.value)}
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
              <Compass className="size-3.5" /> Guide
            </button>
            <StatusBadge tone={dbStatus.startsWith("postgresql: ok") ? "glow" : "signal"} label={dbStatus.startsWith("postgresql: ok") ? "PostgreSQL" : "Offline"} />
            <button
              type="button"
              onClick={() => void handleLogout()}
              aria-label="Sign out"
              className="inline-flex items-center gap-1 rounded-xl border border-hairline px-2.5 py-1.5 text-xs hover:border-destructive/40"
            >
              <LogOut className="size-3.5" /> Sign Out
            </button>
          </div>
        </div>

        <nav aria-label="Primary navigation" className="mx-auto flex max-w-7xl gap-1.5 overflow-x-auto px-4 pb-3">
          {ALL_NAV.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-current={page === item.key ? "page" : undefined}
              onClick={() => setPage(item.key)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs transition ${
                page === item.key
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
            <ShieldAlert className="size-4 shrink-0" />
            <span>{globalError}</span>
          </div>
        )}

        {showOnboarding && (
          <OnboardingWizard
            hasBuildings={buildings.length > 0}
            historyHours={selectedBuilding?.history_hours ?? 0}
            hasForecast={Boolean(forecast?.points?.length)}
            onNavigate={(tab) => setPage(tab as PageKey)}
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
              onOpenBuildings={() => setPage("buildings")}
            />
          )}
          {page === "energy-intelligence" && (
            <EnergyIntelligencePage
              token={session.token}
              defaultFullName={session.user.full_name}
              defaultEmail={session.user.email}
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
              onSelectBuilding={setSelectedBid}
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
