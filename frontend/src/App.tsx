import React, { lazy, Suspense, useEffect, useState } from "react";
import { readSession } from './lib/session';
import {
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  Building2,
  Cpu,
  Database,
  Factory,
  Gauge,
  LayoutDashboard,
  LogOut,
  Settings,
  ShieldAlert,
  Sparkles,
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
} from "./lib/api";
import {
  Backdrop,
  Eyebrow,
  HeroFigure,
  LogoMark,
  StatusBadge,
} from "./components/EnergixBrand";
import { ChartPoint, RechartsEnergyChart } from "./components/RechartsEnergyChart";

const ConsumptionPage = lazy(() => import('./pages/ConsumptionPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));

type PageKey =
  | "consumption"
  | "reports"
  | "overview"
  | "buildings"
  | "forecasting"
  | "personalization"
  | "industrial"
  | "appliances"
  | "anomalies"
  | "optimization"
  | "meters"
  | "models"
  | "settings";

const NAV_ITEMS: Array<{ key: PageKey; label: string; icon: React.ReactNode }> = [
  { key: "consumption", label: "Consumption", icon: <BarChart3 className="size-3.5" /> },
  { key: "reports", label: "Reports", icon: <Database className="size-3.5" /> },
  { key: "overview", label: "Overview", icon: <LayoutDashboard className="size-3.5" /> },
  { key: "forecasting", label: "Energy Forecast", icon: <BarChart3 className="size-3.5" /> },
  { key: "optimization", label: "Recommendations", icon: <Zap className="size-3.5" /> },
  { key: "appliances", label: "Circuit NILM", icon: <Cpu className="size-3.5" /> },
  { key: "buildings", label: "Buildings", icon: <Building2 className="size-3.5" /> },
  { key: "personalization", label: "Personalization", icon: <Sparkles className="size-3.5" /> },
  { key: "industrial", label: "Industrial", icon: <Factory className="size-3.5" /> },
  { key: "anomalies", label: "Anomalies", icon: <AlertTriangle className="size-3.5" /> },
  { key: "meters", label: "Meters & CSV", icon: <Gauge className="size-3.5" /> },
  { key: "models", label: "Model & Data", icon: <Database className="size-3.5" /> },
  { key: "settings", label: "Settings", icon: <Settings className="size-3.5" /> },
];

function MapeComparisonBar({
  label,
  value,
  max,
  tone,
}: {
  label: string;
  value: number;
  max: number;
  tone: "model" | "baseline";
}) {
  return (
    <div className="grid grid-cols-[8rem_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span className={tone === "model" ? "text-foreground" : "text-muted-foreground"}>{label}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-foreground/10">
        <span
          className={`block h-full rounded-full ${tone === "model" ? "bg-glow" : "bg-muted-foreground/60"}`}
          style={{ width: `${Math.min(100, (value / Math.max(max, 1)) * 100)}%` }}
        />
      </span>
      <span className="font-mono text-xs font-medium tabular-nums text-foreground">{value.toFixed(3)}%</span>
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState<AuthSession | null>(() => {
    try { return readSession(localStorage.getItem("energix_session")); }
    catch { return null; }
  });
  // Unmount all organization state and pending effect callbacks on identity changes.
  return <Workspace key={session ? `${session.user.org_id}:${session.user.id}:${session.token}` : 'signed-out'} session={session} setSession={setSession} />;
}

function Workspace({ session, setSession }: {
  session: AuthSession | null;
  setSession: React.Dispatch<React.SetStateAction<AuthSession | null>>;
}) {
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [page, setPage] = useState<PageKey>("overview");
  const [dbStatus, setDbStatus] = useState<string>("checking");
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [buildings, setBuildings] = useState<V1Building[]>([]);
  const [selectedBid, setSelectedBid] = useState<string>("");

  // Live backend data states
  const [readings, setReadings] = useState<ReadingPoint[]>([]);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [forecastMsg, setForecastMsg] = useState<string | null>(null);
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
  const [newAppType, setNewAppType] = useState("hvac_water_heater");
  const [newAppName, setNewAppName] = useState("");
  const [newAppWatts, setNewAppWatts] = useState("");

  // Forms
  const [newBldId, setNewBldId] = useState("");
  const [newBldName, setNewBldName] = useState("");
  const [newBldCat, setNewBldCat] = useState("Residential");
  const [newBldTz, setNewBldTz] = useState("UTC");
  const [newBldArea, setNewBldArea] = useState("");
  const [newMeterId, setNewMeterId] = useState("");
  const [newMeterInterval, setNewMeterInterval] = useState(60);

  const [csvText, setCsvText] = useState("timestamp,kwh,temperature_c\n");
  const [csvIsTest, setCsvIsTest] = useState(true);
  const [opFeedback, setOpFeedback] = useState<string | null>(null);
  const [generatedKey, setGeneratedKey] = useState<string | null>(null);

  const handleLogout = () => {
    localStorage.removeItem("energix_session");
    setSession(null);
    setBuildings([]);
  };

  const checkHealthAndPublic = async () => {
    try {
      const h = await api.dbHealth();
      setDbStatus(`${h.database}: ${h.status} (${h.buildings} buildings, ${h.readings} readings)`);
      setGlobalError(null);
    } catch (e) {
      setDbStatus("disconnected");
      setGlobalError((e as Error).message);
    }
    try {
      setHistMetrics(await api.historicalMetrics());
    } catch {
      setHistMetrics(null);
    }
  };

  useEffect(() => {
    void checkHealthAndPublic();
  }, []);

  const loadBuildings = async (tok: string) => {
    try {
      const res = await api.listBuildings(tok);
      setBuildings(res.buildings);
      if (res.buildings.length > 0 && !res.buildings.some((b) => b.building_id === selectedBid)) {
        setSelectedBid(res.buildings[0].building_id);
      }
      setGlobalError(null);
    } catch (e) {
      const err = e as { status?: number; message: string };
      if (err.status === 401) {
        handleLogout();
      } else {
        setGlobalError(err.message);
      }
    }
  };

  useEffect(() => {
    if (session?.token) {
      void loadBuildings(session.token);
    }
  }, [session?.token]);

  useEffect(() => {
    if (!session?.token || !selectedBid) return;
    const tok = session.token;
    setForecastMsg(null);

    void api.getReadings(tok, selectedBid).then((r) => setReadings(r.readings)).catch(() => setReadings([]));
    void api
      .latestForecast(tok, selectedBid)
      .then((f) => setForecast(f))
      .catch((e: Error) => {
        setForecast(null);
        setForecastMsg(e.message);
      });
    void api.personalizationStatus(tok, selectedBid).then((p) => setPersonalization(p)).catch(() => setPersonalization(null));
    void api.industrialAnalytics(tok, selectedBid).then((x) => setIndustrial(x)).catch(() => setIndustrial(null));
    void api.getAnomalies(tok, selectedBid).then((a) => setAnomalies(a.anomalies)).catch(() => setAnomalies([]));
    void api.getRecommendations(tok, selectedBid).then((r) => setRecs(r)).catch(() => setRecs(null));
    void api.listMeters(tok, selectedBid).then((m) => setMeters(m.meters)).catch(() => setMeters([]));
    void api.getDatasets(tok).then((d) => setDatasets(d.datasets)).catch(() => setDatasets([]));
    void api.getModels(tok).then((m) => setModels(m.models)).catch(() => setModels([]));
    void api.getTariffs(tok).then((t) => setTariffs(t.tariffs)).catch(() => setTariffs([]));
    void api.nilmEligibility(tok, selectedBid).then((x) => setNilmEligibility(x)).catch(() => setNilmEligibility(null));
    void api.nilmLatest(tok, selectedBid).then((x) => setNilmLatest(x)).catch(() => setNilmLatest(null));
    void api.nilmMetrics(tok).then((x) => setNilmMetrics(x)).catch(() => setNilmMetrics(null));
    void api.listAppliances(tok, selectedBid).then((x) => setAppliances(x.appliances)).catch(() => setAppliances([]));
  }, [session?.token, selectedBid]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      const res =
        authMode === "login"
          ? await api.login(email, password)
          : await api.register({ email, password, full_name: fullName, organization_name: orgName });
      const sess: AuthSession = { token: res.access_token, user: res.user };
      localStorage.setItem("energix_session", JSON.stringify(sess));
      setSession(sess);
    } catch (err) {
      setAuthError((err as Error).message);
    }
  };

  const selectedBuilding = buildings.find((b) => b.building_id === selectedBid) || null;

  // Merge recorded telemetry seamlessly into predicted day-ahead horizon for the Lovable ComposedChart
  const combinedSeries: ChartPoint[] = [
    ...readings.map((r) => ({ t: r.timestamp_utc, actual: r.energy_kwh, forecast: null })),
    ...(forecast?.points.map((p) => ({ t: p.timestamp_local || p.timestamp_utc, actual: null, forecast: p.predicted_kwh })) ?? []),
  ];
  const expectedForecastKwh =
    forecast && forecast.points.length
      ? forecast.points.reduce((acc, p) => acc + p.predicted_kwh, 0).toFixed(1)
      : "—";
  const peakPoint =
    forecast && forecast.points.length
      ? forecast.points.reduce((best, cur) => (cur.predicted_kwh > best.predicted_kwh ? cur : best), forecast.points[0])
      : null;

  const inputCls =
    "w-full rounded-xl border border-hairline bg-background/70 px-3.5 py-2 text-sm text-foreground placeholder:text-muted-foreground/70 focus:border-glow focus:outline-none";

  if (!session) {
    return (
      <div className="relative min-h-screen flex items-center justify-center p-4">
        <Backdrop />
        <div className="glass-panel page-enter w-full max-w-md rounded-3xl p-7">
          <div className="flex items-center gap-3 mb-5">
            <LogoMark className="size-8" />
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-foreground">
                ENERGIX <span className="text-glow">AI</span>
              </h1>
              <Eyebrow>Universal Energy &amp; Circuit Intelligence</Eyebrow>
            </div>
          </div>

          <div className="mb-5 flex gap-2 border-b border-hairline pb-3">
            <button
              type="button"
              onClick={() => setAuthMode("login")}
              className={`rounded-full px-4 py-1.5 text-xs font-medium transition-colors ${
                authMode === "login" ? "glass-pill text-foreground border-glow/40" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setAuthMode("register")}
              className={`rounded-full px-4 py-1.5 text-xs font-medium transition-colors ${
                authMode === "register" ? "glass-pill text-foreground border-glow/40" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Register Organization
            </button>
          </div>

          {globalError && <p role="alert" className="mb-4 text-sm text-destructive">{globalError}</p>}
          {authError && (
            <div className="mb-4 rounded-xl border border-destructive/40 bg-destructive/15 px-3.5 py-2.5 text-xs text-destructive">
              {authError}
            </div>
          )}

          <form onSubmit={handleAuthSubmit} className="space-y-3.5">
            {authMode === "register" && (
              <>
                <div>
                  <Eyebrow className="mb-1">Full Name</Eyebrow>
                  <input className={inputCls} value={fullName} onChange={(e) => setFullName(e.target.value)} required />
                </div>
                <div>
                  <Eyebrow className="mb-1">Organization Name</Eyebrow>
                  <input className={inputCls} value={orgName} onChange={(e) => setOrgName(e.target.value)} required />
                </div>
              </>
            )}
            <div>
              <Eyebrow className="mb-1">Email</Eyebrow>
              <input type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div>
              <Eyebrow className="mb-1">Password</Eyebrow>
              <input type="password" className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required />
            </div>
            <button
              type="submit"
              className="mt-2 w-full rounded-full bg-brand px-4 py-2.5 text-sm font-medium text-foreground transition-opacity hover:opacity-90"
            >
              {authMode === "login" ? "Access Live Platform" : "Create Multi-Tenant Workspace"}
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between border-t border-hairline pt-4 text-[11px] text-muted-foreground">
            <span className="truncate font-mono">{dbStatus}</span>
            <span className="font-mono text-glow">PG16</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative min-h-screen text-foreground">
      <Backdrop />

      {/* Lovable sticky frosted header */}
      <header className="sticky top-0 z-40 border-b border-hairline bg-background/75 backdrop-blur-xl">
        <div className="mx-auto flex h-[4.5rem] w-full max-w-[1360px] items-center justify-between gap-4 px-5 sm:px-8">
          <button
            type="button"
            onClick={() => setPage("overview")}
            className="flex items-center gap-2.5 text-left outline-none"
          >
            <LogoMark className="size-7 shrink-0" />
            <div>
              <span className="text-[17px] font-semibold tracking-tight text-foreground">
                ENERGIX <span className="text-glow">AI</span>
              </span>
              <span className="hidden sm:block font-mono text-[10px] tracking-[0.14em] text-muted-foreground">
                {session.user.org_id} · {dbStatus.startsWith("postgresql: ok") ? "POSTGRES LIVE" : dbStatus.toUpperCase()}
              </span>
            </div>
          </button>

          <nav aria-label="Main" className="hidden xl:flex items-center gap-1">
            {NAV_ITEMS.slice(0, 6).map((item) => {
              const active = page === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setPage(item.key)}
                  className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors ${
                    active ? "glass-pill text-foreground border-glow/40" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2.5">
            <div className="glass-pill flex items-center gap-2 rounded-full px-3 py-1.5">
              <Building2 className="size-3.5 text-glow shrink-0" />
              <select
                aria-label="Select building"
                value={selectedBid}
                onChange={(e) => setSelectedBid(e.target.value)}
                className="bg-transparent text-xs font-medium text-foreground focus:outline-none max-w-[11rem] sm:max-w-[15rem]"
              >
                {buildings.length === 0 && <option className="bg-card text-foreground" value="">No buildings registered</option>}
                {buildings.map((b) => (
                  <option className="bg-card text-foreground" key={b.building_id} value={b.building_id}>
                    {b.display_name} ({b.building_category})
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              title="Sign out"
              className="glass-pill flex size-9 items-center justify-center rounded-full text-muted-foreground hover:text-foreground"
            >
              <LogOut className="size-3.5" />
            </button>
          </div>
        </div>

        {/* Clean secondary workflow rail so all 11 views stay one click away */}
        <div className="border-t border-hairline bg-background/40">
          <div className="mx-auto flex max-w-[1360px] items-center gap-1.5 overflow-x-auto px-5 py-2 sm:px-8">
            {NAV_ITEMS.map((item) => {
              const active = page === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setPage(item.key)}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs transition-colors ${
                    active
                      ? "bg-brand/25 text-glow border border-glow/40"
                      : "text-muted-foreground hover:bg-surface/60 hover:text-foreground"
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1360px] space-y-6 px-5 py-7 sm:px-8 page-enter">
        {globalError && (
          <div className="rounded-2xl border border-destructive/40 bg-destructive/15 px-4 py-3 text-sm text-destructive flex items-center gap-2.5">
            <ShieldAlert className="size-4 shrink-0" />
            <span>{globalError}</span>
          </div>
        )}
        {opFeedback && (
          <div className="glass-pill rounded-2xl border-glow/40 px-4 py-3 text-xs text-glow">
            {opFeedback}
          </div>
        )}

        {/* PAGE 1: LOVABLE OVERVIEW HERO */}
        {page === "consumption" && <Suspense fallback={<p role="status">Loading consumption page…</p>}><ConsumptionPage token={session.token} buildingId={selectedBid} /></Suspense>}
        {page === "reports" && <Suspense fallback={<p role="status">Loading reports page…</p>}><ReportsPage token={session.token} buildingId={selectedBid} /></Suspense>}
        {page === "overview" && (
          <section className="space-y-6">
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
              <div className="min-w-0">
                <Eyebrow>
                  {selectedBuilding ? `${selectedBuilding.building_category} · ${selectedBuilding.timezone}` : "Portfolio awaiting onboarding"} · Live PostgreSQL Telemetry
                </Eyebrow>
                <div className="mt-2 flex flex-wrap items-center gap-3">
                  <h2 className="text-3xl font-medium tracking-tight text-foreground sm:text-[2.125rem]">
                    {selectedBuilding ? selectedBuilding.display_name : "No Building Registered"}
                  </h2>
                  {selectedBuilding && (
                    <StatusBadge
                      label={`LEVEL ${selectedBuilding.forecasting_level}`}
                      tone={selectedBuilding.forecasting_level >= 2 ? "glow" : "signal"}
                    />
                  )}
                </div>
              </div>

              <div className="grid gap-5 sm:grid-cols-3 sm:gap-6 lg:gap-8">
                <HeroFigure label="24h Expected Use" value={expectedForecastKwh} unit="kWh" />
                <HeroFigure
                  label="Predicted Peak"
                  value={peakPoint ? peakPoint.predicted_kwh.toFixed(1) : "—"}
                  unit="kWh/h"
                />
                <HeroFigure
                  label="Observed History"
                  value={selectedBuilding ? String(selectedBuilding.history_hours) : "0"}
                  unit="hrs"
                />
              </div>
            </div>

            <div className="relative">
              <div
                aria-hidden="true"
                className="animate-breathe pointer-events-none absolute inset-x-[8%] -top-8 h-32 rounded-[50%] bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--glow)_40%,transparent),color-mix(in_oklab,var(--brand)_20%,transparent)_55%,transparent)] blur-2xl"
              />
              <div className="glass-panel relative rounded-3xl px-5 pb-5 pt-5 sm:px-6">
                <div className="flex flex-wrap items-center justify-between gap-4 mb-3">
                  <div className="flex items-center gap-2.5">
                    <h3 className="text-base font-medium text-foreground">Energy trajectory</h3>
                    <span className="text-xs text-muted-foreground">Recorded kWh flowing into day-ahead forecast</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
                    <span className="flex items-center gap-2">
                      <span className="h-0.5 w-4 rounded bg-glow" /> Recorded
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="w-4 border-t-2 border-dashed border-foreground" /> Forecast
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="size-2 rounded-full bg-signal" /> Peak
                    </span>
                  </div>
                </div>
                <RechartsEnergyChart data={combinedSeries} unit="kWh" height={330} />
              </div>
            </div>

            <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
              <div className="glass-panel rounded-3xl p-5 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Eyebrow>Preserved BDG2 Benchmark Reliability</Eyebrow>
                    <StatusBadge label="VERIFIED" tone="glow" />
                  </div>
                  <span className="font-mono text-xs text-muted-foreground">Dec 2017 Holdout</span>
                </div>
                {histMetrics ? (
                  <div className="grid gap-4 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center sm:gap-8">
                    <div>
                      <p className="text-3xl font-medium tracking-tight tabular-nums text-foreground">
                        {(((histMetrics.baseline_mape - histMetrics.mape) / histMetrics.baseline_mape) * 100).toFixed(2)}%
                      </p>
                      <p className="text-xs text-muted-foreground">forecasting error reduction (not energy savings)</p>
                    </div>
                    <div className="space-y-2.5">
                      <MapeComparisonBar label="LightGBM" value={histMetrics.mape} max={15} tone="model" />
                      <MapeComparisonBar label="Weekly baseline" value={histMetrics.baseline_mape} max={15} tone="baseline" />
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-muted-foreground">Historical benchmark metrics unavailable.</p>
                )}
              </div>

              <div className="glass-panel rounded-3xl p-5 flex flex-col justify-between gap-4">
                <div>
                  <Eyebrow>Top Actionable Spotlight</Eyebrow>
                  {recs && recs.recommendations.length > 0 ? (
                    <div className="mt-2 space-y-1.5">
                      <div className="text-base font-medium text-foreground">{recs.recommendations[0].title}</div>
                      <p className="text-xs text-muted-foreground">{recs.recommendations[0].reason}</p>
                    </div>
                  ) : (
                    <p className="mt-2 text-xs text-muted-foreground">
                      Ingest meter telemetry to unlock domain-verified operational recommendations and anomaly alerts ({anomalies.length} active).
                    </p>
                  )}
                </div>
                <div className="flex items-center justify-between border-t border-hairline pt-3">
                  <span className="font-mono text-xs text-glow">
                    Anomalies active: {anomalies.length}
                  </span>
                  <button
                    type="button"
                    onClick={() => setPage("optimization")}
                    className="inline-flex items-center gap-1 text-xs font-medium text-foreground hover:text-glow"
                  >
                    Inspect actions <ArrowUpRight className="size-3.5" />
                  </button>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* PAGE 2: BUILDINGS REGISTRY & CLASSIFICATION */}
        {page === "buildings" && (
          <section className="space-y-5">
            <Eyebrow>Organization Registry &amp; Assisted Domain Classifier</Eyebrow>
            <form
              className="glass-panel rounded-3xl p-5 grid grid-cols-1 md:grid-cols-6 gap-3"
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await api.registerBuilding(session.token, {
                    building_id: newBldId,
                    display_name: newBldName,
                    building_category: newBldCat,
                    timezone: newBldTz,
                    floor_area_m2: newBldArea ? Number(newBldArea) : undefined,
                  });
                  setNewBldId("");
                  setNewBldName("");
                  setNewBldArea("");
                  await loadBuildings(session.token);
                  setOpFeedback(`Building registered (Level 0 AWAITING DATA).`);
                } catch (err) {
                  setOpFeedback(`Error: ${(err as Error).message}`);
                }
              }}
            >
              <input className={inputCls} placeholder="ID (e.g. HOME_01)" value={newBldId} onChange={(e) => setNewBldId(e.target.value)} required />
              <input className={inputCls} placeholder="Display Name" value={newBldName} onChange={(e) => setNewBldName(e.target.value)} required />
              <select className={inputCls} value={newBldCat} onChange={(e) => setNewBldCat(e.target.value)}>
                <option className="bg-card" value="Residential">Residential</option>
                <option className="bg-card" value="Commercial">Commercial</option>
                <option className="bg-card" value="Education">Education</option>
                <option className="bg-card" value="Industrial">Industrial</option>
                <option className="bg-card" value="Unknown">Unknown (Auto-classify later)</option>
              </select>
              <input className={inputCls} placeholder="Timezone (UTC)" value={newBldTz} onChange={(e) => setNewBldTz(e.target.value)} required />
              <input className={inputCls} placeholder="Area m² (opt)" value={newBldArea} onChange={(e) => setNewBldArea(e.target.value)} />
              <button type="submit" className="rounded-xl bg-brand px-4 py-2 text-xs font-medium text-foreground hover:opacity-90">
                Register Building
              </button>
            </form>

            <div className="glass-panel rounded-3xl overflow-x-auto p-2">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-hairline font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3">Building ID</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Level</th>
                    <th className="px-4 py-3">History</th>
                    <th className="px-4 py-3">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {buildings.map((b) => (
                    <tr key={b.building_id} className="hover:bg-surface/40">
                      <td className="px-4 py-3 font-medium text-foreground">{b.building_id}</td>
                      <td className="px-4 py-3 text-muted-foreground">{b.building_category}</td>
                      <td className="px-4 py-3">
                        <StatusBadge label={`L${b.forecasting_level}`} tone={b.forecasting_level >= 2 ? "glow" : "signal"} />
                      </td>
                      <td className="px-4 py-3 font-mono tabular-nums text-foreground">{b.history_hours} h</td>
                      <td className="px-4 py-3 flex gap-2">
                        <button
                          type="button"
                          onClick={() => setSelectedBid(b.building_id)}
                          className="glass-pill rounded-full px-3 py-1 text-xs text-foreground hover:border-glow/40"
                        >
                          Select
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              const clsRes = await api.classifyBuilding(session.token, b.building_id);
                              setOpFeedback(
                                `Classifier -> ${String(clsRes.predicted_category)} (conf=${String(clsRes.confidence)}): ${String(clsRes.note || clsRes.status)}`
                              );
                            } catch (err) {
                              setOpFeedback(`Classify failed: ${(err as Error).message}`);
                            }
                          }}
                          className="glass-pill rounded-full px-3 py-1 text-xs text-glow hover:border-glow/40"
                        >
                          Run Classifier
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* PAGE 3: DAY-AHEAD FORECASTING */}
        {page === "forecasting" && (
          <section className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <Eyebrow>Day-Ahead Universal Forecaster</Eyebrow>
                <h2 className="mt-1 text-2xl font-medium text-foreground">
                  {selectedBuilding ? selectedBuilding.display_name : "Select Building"}
                </h2>
              </div>
              {selectedBid && (
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const f = await api.generateForecast(session.token, selectedBid);
                      setForecast(f);
                      setForecastMsg(null);
                      setOpFeedback(`Generated forecast run ${f.run_id} via ${f.model_id} (degraded=${String(f.degraded)}).`);
                    } catch (err) {
                      setOpFeedback(`Forecast blocked: ${(err as Error).message}`);
                    }
                  }}
                  className="rounded-full bg-brand px-4 py-2 text-xs font-medium text-foreground hover:opacity-90"
                >
                  Generate Day-Ahead Forecast
                </button>
              )}
            </div>

            {forecastMsg && !forecast && (
              <div className="rounded-2xl border border-signal/40 bg-signal/10 px-4 py-3 text-xs text-signal">{forecastMsg}</div>
            )}

            <div className="glass-panel rounded-3xl p-5 space-y-4">
              {forecast && (
                <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground font-mono">
                  <span>Model: <strong className="text-foreground">{forecast.model_id}</strong></span>
                  <span>Origin: <strong className="text-foreground">{forecast.forecast_origin_utc}</strong></span>
                  <span>Version: <strong className="text-foreground">v{forecast.version}</strong></span>
                  <StatusBadge label={forecast.degraded ? "LIMITED HISTORY" : forecast.status.toUpperCase()} tone={forecast.degraded ? "signal" : "glow"} />
                </div>
              )}
              <RechartsEnergyChart
                data={forecast ? forecast.points.map((p) => ({ t: p.timestamp_local || p.timestamp_utc, forecast: p.predicted_kwh })) : []}
                unit="kWh"
                height={320}
              />
            </div>
          </section>
        )}

        {/* PAGE 4: PERSONALIZATION + ROLLBACK */}
        {page === "personalization" && (
          <section className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <Eyebrow>Chronological Holdout Validation Gate</Eyebrow>
                <h2 className="mt-1 text-2xl font-medium text-foreground">Building Personalization &amp; Rollback</h2>
              </div>
              {selectedBid && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        const j = await api.trainPersonalized(session.token, selectedBid);
                        setOpFeedback(`Queued personalization job ${j.job_id} (${j.status}).`);
                      } catch (err) {
                        setOpFeedback(`Error: ${(err as Error).message}`);
                      }
                    }}
                    className="rounded-full bg-brand px-4 py-2 text-xs font-medium text-foreground hover:opacity-90"
                  >
                    Run Chronological Personalization Evaluation
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        const res = await api.rollbackPersonalized(session.token, selectedBid);
                        setPersonalization(await api.personalizationStatus(session.token, selectedBid));
                        setOpFeedback(`Rollback status: ${String(res.lifecycle_status || res.message || "updated")}`);
                      } catch (err) {
                        setOpFeedback(`Rollback error: ${(err as Error).message}`);
                      }
                    }}
                    className="glass-pill rounded-full px-4 py-2 text-xs font-medium text-foreground hover:border-glow/40"
                  >
                    Rollback to Prior / Global Model
                  </button>
                </div>
              )}
            </div>
            <pre className="glass-panel rounded-3xl p-5 font-mono text-xs text-muted-foreground overflow-x-auto">
              {personalization ? JSON.stringify(personalization, null, 2) : "Select a building to inspect personalization readiness."}
            </pre>
          </section>
        )}

        {/* PAGE 5: INDUSTRIAL ANALYTICS */}
        {page === "industrial" && (
          <section className="space-y-5">
            <div>
              <Eyebrow>Shift-Wise Demand &amp; Power Factor Intelligence</Eyebrow>
              <h2 className="mt-1 text-2xl font-medium text-foreground">Industrial Analytics (Advisory Decision Support)</h2>
            </div>
            <pre className="glass-panel rounded-3xl p-5 font-mono text-xs text-muted-foreground overflow-x-auto">
              {industrial ? JSON.stringify(industrial, null, 2) : "No industrial telemetry loaded."}
            </pre>
          </section>
        )}

        {/* PAGE 6: RESIDENTIAL CIRCUIT-LEVEL NILM */}
        {page === "appliances" && (
          <section className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <Eyebrow>1-Minute Causal Seq2PointCNN Circuit Disaggregation</Eyebrow>
                <div className="mt-1 flex flex-wrap items-center gap-3">
                  <h2 className="text-2xl font-medium text-foreground">Residential Circuit-Level NILM (UCI ID 235)</h2>
                  {nilmEligibility && (
                    <StatusBadge
                      label={String(nilmEligibility.status_code || "UNKNOWN")}
                      tone={nilmEligibility.eligible ? "glow" : "signal"}
                    />
                  )}
                </div>
              </div>
              <button
                type="button"
                disabled={!selectedBid || !(nilmEligibility?.eligible)}
                onClick={async () => {
                  if (!selectedBid) return;
                  try {
                    const stream = await api.fetchUciBenchmarkStream(session.token, 180);
                    await api.runNilmInference(session.token, {
                      building_id: selectedBid,
                      unit: stream.unit,
                      sampling_interval_seconds: stream.sampling_interval_seconds,
                      readings: stream.readings,
                    });
                    setOpFeedback(`Executed 1-min NILM Seq2Point inference on 180m slice from UCI ID 235 (NOT live campus meter).`);
                    setNilmLatest(await api.nilmLatest(session.token, selectedBid));
                  } catch (err) {
                    setOpFeedback(`NILM error: ${(err as Error).message}`);
                  }
                }}
                className="rounded-full bg-brand px-4 py-2 text-xs font-medium text-foreground hover:opacity-90 disabled:opacity-40"
              >
                Run 1-Min UCI Benchmark Disaggregation
              </button>
            </div>

            {nilmEligibility && !nilmEligibility.eligible && (
              <div className="rounded-2xl border border-signal/40 bg-signal/10 p-4 text-xs text-signal space-y-1">
                <div className="font-semibold">NILM Blocked ({String(nilmEligibility.status_code)})</div>
                {Array.isArray(nilmEligibility.reasons) &&
                  nilmEligibility.reasons.map((reason, idx) => <div key={idx}>{String(reason)}</div>)}
                <div className="text-muted-foreground">
                  Register a Residential building with a 60s meter under Meters &amp; CSV to run valid 1-minute NILM.
                </div>
              </div>
            )}

            <form
              className="glass-panel rounded-3xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs"
              onSubmit={async (e) => {
                e.preventDefault();
                if (!selectedBid) return;
                try {
                  await api.registerAppliance(session.token, {
                    building_id: selectedBid,
                    appliance_type_code: newAppType,
                    name: newAppName,
                    rated_power_w: newAppWatts ? Number(newAppWatts) : undefined,
                  });
                  setNewAppName("");
                  setNewAppWatts("");
                  setAppliances((await api.listAppliances(session.token, selectedBid)).appliances);
                  setOpFeedback("Confirmed circuit/appliance registered in PostgreSQL.");
                } catch (err) {
                  setOpFeedback(`Appliance registration rejected: ${(err as Error).message}`);
                }
              }}
            >
              <select className={inputCls} value={newAppType} onChange={(e) => setNewAppType(e.target.value)}>
                <option className="bg-card" value="hvac_water_heater">Water Heater / HVAC Circuit</option>
                <option className="bg-card" value="kitchen_submeter">Kitchen Circuit</option>
                <option className="bg-card" value="laundry_submeter">Laundry &amp; Fridge Circuit</option>
              </select>
              <input className={inputCls} placeholder="Circuit / Device Name" value={newAppName} onChange={(e) => setNewAppName(e.target.value)} required />
              <input className={inputCls} placeholder="Rated Power W (opt)" value={newAppWatts} onChange={(e) => setNewAppWatts(e.target.value)} />
              <button type="submit" disabled={!selectedBid} className="glass-pill rounded-xl px-3 py-2 font-medium text-foreground hover:border-glow/40 disabled:opacity-40">
                Register Confirmed Circuit
              </button>
            </form>

            {nilmLatest && Boolean(nilmLatest.has_nilm_run) && (
              <>
                <div className="glass-pill rounded-2xl px-4 py-3 text-xs text-muted-foreground flex flex-wrap items-center justify-between gap-2">
                  <span>{String(nilmLatest.provenance_disclosure || "")}</span>
                  <StatusBadge label="NILM ESTIMATE (is_measured=false)" tone="signal" />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
                  <div className="glass-panel rounded-2xl p-4">
                    <Eyebrow>Aggregate Energy</Eyebrow>
                    <div className="mt-1.5 text-2xl font-medium tabular-nums text-foreground">{String(nilmLatest.aggregate_energy_kwh)} kWh</div>
                  </div>
                  <div className="glass-panel rounded-2xl p-4">
                    <Eyebrow>Disaggregated (3 Circuits)</Eyebrow>
                    <div className="mt-1.5 text-2xl font-medium tabular-nums text-glow">{String(nilmLatest.disaggregated_energy_kwh)} kWh</div>
                  </div>
                  <div className="glass-panel rounded-2xl p-4">
                    <Eyebrow>Unallocated Residual</Eyebrow>
                    <div className="mt-1.5 text-2xl font-medium tabular-nums text-signal">{String(nilmLatest.unallocated_residual_kwh)} kWh</div>
                  </div>
                  <div className="glass-panel rounded-2xl p-4">
                    <Eyebrow>Minutes Analyzed</Eyebrow>
                    <div className="mt-1.5 text-2xl font-medium tabular-nums text-foreground">{String(nilmLatest.points_analyzed)}</div>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                  {Array.isArray(nilmLatest.summary_by_circuit) &&
                    (nilmLatest.summary_by_circuit as Array<Record<string, unknown>>).map((c) => (
                      <div key={String(c.appliance_type_code)} className="glass-panel rounded-2xl p-4 space-y-1.5">
                        <div className="font-medium text-sm text-foreground">{String(c.display_name)}</div>
                        <div className="tabular-nums text-glow">
                          {String(c.estimated_energy_kwh)} kWh ({Math.round(Number(c.share_of_aggregate || 0) * 100)}%)
                        </div>
                        <div className="tabular-nums text-muted-foreground">
                          Mean {String(c.mean_power_w)} W · Peak {String(c.peak_power_w)} W
                        </div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          Active: {String(c.active_intervals)}/{String(c.total_intervals)} (NILM Estimate)
                        </div>
                      </div>
                    ))}
                </div>

                {Array.isArray(nilmLatest.predictions) && (
                  <div className="glass-panel rounded-3xl p-5">
                    <div className="flex items-center justify-between mb-3">
                      <h3 className="text-sm font-medium text-foreground">HVAC &amp; Water Heater Estimated Power (W)</h3>
                      <span className="font-mono text-[11px] text-muted-foreground">Causal Seq2PointCNN · Lookahead 0m</span>
                    </div>
                    <RechartsEnergyChart
                      data={(nilmLatest.predictions as Array<Record<string, unknown>>)
                        .filter((p) => p.appliance_type_code === "hvac_water_heater")
                        .map((p) => ({ t: String(p.timestamp_utc), forecast: Number(p.estimated_power_w || 0) }))}
                      unit="W"
                      height={260}
                    />
                  </div>
                )}

                {Array.isArray(nilmLatest.recommendations) && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                    {(nilmLatest.recommendations as Array<Record<string, unknown>>).map((r, i) => (
                      <div key={i} className="glass-panel rounded-2xl p-4 space-y-1.5">
                        <div className="font-medium text-sm text-foreground">{String(r.title)}</div>
                        <div className="text-muted-foreground">{String(r.reason)}</div>
                        <div className="font-mono text-glow">
                          Est. Saving: {String(r.estimated_saving_kwh)} kWh (₹{String(r.estimated_saving_inr)}) — {String(r.assumption)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}

            <div className="glass-panel rounded-3xl p-5 text-xs space-y-2">
              <Eyebrow>Circuit Benchmark &amp; Registered Circuits ({appliances.length})</Eyebrow>
              {nilmMetrics && (
                <div className="text-muted-foreground">
                  Selected: <strong className="text-foreground">{String(nilmMetrics.selected_model_name)}</strong> · Test Macro MAE:{" "}
                  <strong className="text-glow tabular-nums">
                    {String(((nilmMetrics.test_metrics as Record<string, Record<string, unknown>>)?.seq2point_cnn)?.macro_mae_w)} W
                  </strong>{" "}
                  vs Baseline{" "}
                  <span className="tabular-nums">
                    {String(((nilmMetrics.test_metrics as Record<string, Record<string, unknown>>)?.empirical_baseline)?.macro_mae_w)} W
                  </span>{" "}
                  · Constrained Conservation Violations: 0 (UCI ID 235 chronological holdout; individual plug NILM blocked awaiting REFIT/UK-DALE).
                </div>
              )}
              <pre className="rounded-xl bg-background/60 p-3 overflow-x-auto font-mono text-muted-foreground">
                {JSON.stringify(appliances, null, 2)}
              </pre>
            </div>
          </section>
        )}

        {/* PAGE 7: ANOMALIES */}
        {page === "anomalies" && (
          <section className="space-y-5">
            <Eyebrow>Multi-Method Anomaly &amp; Data Quality Faults</Eyebrow>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {anomalies.length === 0 && (
                <div className="glass-panel rounded-2xl p-5 text-xs text-muted-foreground">
                  No anomalies detected in persisted telemetry for {selectedBid || "selected building"}.
                </div>
              )}
              {anomalies.map((a, i) => (
                <div key={i} className="glass-panel rounded-2xl p-4 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-medium text-foreground">{a.timestamp}</span>
                    <StatusBadge
                      label={`${a.anomaly_class} · ${a.severity}`}
                      tone={a.anomaly_class === "data_quality" ? "signal" : "danger"}
                    />
                  </div>
                  <p className="text-muted-foreground">{a.supporting_explanation}</p>
                  <div className="font-mono text-[11px] text-muted-foreground">Method: {a.detection_method}</div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* PAGE 8: OPTIMIZATION RECOMMENDATIONS */}
        {page === "optimization" && (
          <section className="space-y-5">
            <Eyebrow>Domain-Aware Optimization &amp; Tariff Scenarios</Eyebrow>
            {recs && (
              <>
                <div className="glass-pill rounded-2xl px-4 py-3 text-xs text-muted-foreground">
                  Tariff: <strong className="text-foreground">{recs.tariff_summary.tariff_type.toUpperCase()}</strong> ({recs.tariff_summary.currency}{" "}
                  {recs.tariff_summary.flat_rate_per_kwh}/kWh) — {recs.disclaimer}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {recs.recommendations.map((r, i) => (
                    <div key={i} className="glass-panel rounded-2xl p-5 text-xs space-y-2">
                      <div className="text-sm font-medium text-foreground">{r.title}</div>
                      <p className="text-muted-foreground">{r.reason}</p>
                      <div className="font-mono text-glow">
                        Est. Energy Saving: {r.estimated_energy_saving_kwh} kWh | Cost: {r.currency} {r.estimated_cost_saving}
                      </div>
                    </div>
                  ))}
                  {recs.recommendations.length === 0 && (
                    <div className="glass-panel rounded-2xl p-5 text-xs text-muted-foreground">
                      No optimization recommendations triggered over the current observed history.
                    </div>
                  )}
                </div>
              </>
            )}
          </section>
        )}

        {/* PAGE 9: METER MANAGEMENT & CSV IMPORT */}
        {page === "meters" && (
          <section className="space-y-5">
            <Eyebrow>Meter Registration &amp; Provenance-Tagged CSV Ingestion</Eyebrow>
            <form
              className="glass-panel rounded-3xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs"
              onSubmit={async (e) => {
                e.preventDefault();
                if (!selectedBid) return;
                try {
                  await api.registerMeter(session.token, {
                    meter_id: newMeterId,
                    building_id: selectedBid,
                    meter_name: `Smart Meter ${newMeterId}`,
                    sampling_interval_seconds: newMeterInterval,
                    unit: newMeterInterval <= 60 ? "W" : "kWh",
                  });
                  setNewMeterId("");
                  setMeters((await api.listMeters(session.token, selectedBid)).meters);
                  setNilmEligibility(await api.nilmEligibility(session.token, selectedBid));
                  setOpFeedback(`Meter registered (${newMeterInterval}s sampling) for ${selectedBid}.`);
                } catch (err) {
                  setOpFeedback(`Meter error: ${(err as Error).message}`);
                }
              }}
            >
              <input className={inputCls} placeholder="Meter ID (e.g. MTR_HOME_1M)" value={newMeterId} onChange={(e) => setNewMeterId(e.target.value)} required />
              <select className={inputCls} value={newMeterInterval} onChange={(e) => setNewMeterInterval(Number(e.target.value))}>
                <option className="bg-card" value={60}>60s (1-Minute — NILM Eligible)</option>
                <option className="bg-card" value={3600}>3600s (Hourly — Forecasting Only)</option>
              </select>
              <div className="flex items-center font-mono text-muted-foreground">Target: {selectedBid || "None"}</div>
              <button type="submit" disabled={!selectedBid} className="rounded-xl bg-brand px-4 py-2 font-medium text-foreground hover:opacity-90 disabled:opacity-40">
                Register Meter
              </button>
            </form>

            <div className="glass-panel rounded-3xl p-5 space-y-3">
              <div className="text-xs font-medium text-foreground">Import Readings CSV for {selectedBid || "selected building"}</div>
              <textarea
                rows={4}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background/70 p-3 font-mono text-xs text-foreground focus:border-glow focus:outline-none"
              />
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <input type="checkbox" checked={csvIsTest} onChange={(e) => setCsvIsTest(e.target.checked)} />
                  Mark rows explicitly as test_data provenance
                </label>
                <button
                  type="button"
                  disabled={!selectedBid}
                  onClick={async () => {
                    try {
                      const res = await api.uploadCsv(session.token, selectedBid, csvText, csvIsTest);
                      setOpFeedback(`CSV imported (${res.provenance_class}): inserted=${res.inserted}, updated=${res.updated}, duplicates=${res.duplicates}.`);
                      await loadBuildings(session.token);
                    } catch (err) {
                      setOpFeedback(`CSV error: ${(err as Error).message}`);
                    }
                  }}
                  className="rounded-full bg-brand px-4 py-2 text-xs font-medium text-foreground hover:opacity-90 disabled:opacity-40"
                >
                  Import CSV to PostgreSQL
                </button>
              </div>
            </div>

            <pre className="glass-panel rounded-3xl p-5 font-mono text-xs text-muted-foreground overflow-x-auto">
              Registered Meters: {JSON.stringify(meters, null, 2)}
            </pre>
          </section>
        )}

        {/* PAGE 10: DATASETS & MODELS */}
        {page === "models" && (
          <section className="space-y-5">
            <Eyebrow>Verified Dataset Provenance &amp; Model Promotion Registry</Eyebrow>
            <div className="space-y-3">
              {models.map((m) => (
                <div key={String(m.model_id)} className="glass-panel rounded-2xl p-4 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="font-medium text-sm text-foreground">
                      {String(m.model_id)} <StatusBadge label={String(m.lifecycle_status)} tone={m.lifecycle_status === "ACTIVE" ? "glow" : "muted"} />
                    </div>
                    <div className="mt-1 font-mono text-muted-foreground">{String(m.domain_scope)} — SHA256: {String(m.artifact_sha256).slice(0, 16)}...</div>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await api.promoteModel(session.token, String(m.model_id));
                        setOpFeedback(`Promoted model '${String(m.model_id)}' to ACTIVE.`);
                        setModels((await api.getModels(session.token)).models);
                      } catch (err) {
                        setOpFeedback(`Promotion denied: ${(err as Error).message}`);
                      }
                    }}
                    className="glass-pill rounded-full px-3.5 py-1.5 font-medium text-foreground hover:border-glow/40"
                  >
                    Promote Active
                  </button>
                </div>
              ))}
            </div>
            <pre className="glass-panel rounded-3xl p-5 font-mono text-xs text-muted-foreground overflow-x-auto">
              Verified Datasets: {JSON.stringify(datasets, null, 2)}
            </pre>
          </section>
        )}

        {/* PAGE 11: ORGANIZATION SETTINGS */}
        {page === "settings" && (
          <section className="space-y-5">
            <Eyebrow>Organization Scoped Credentials &amp; Tariffs</Eyebrow>
            <div className="glass-panel rounded-3xl p-5 space-y-3 text-xs">
              <div className="font-medium text-sm text-foreground">Generate Organization Scoped API Key</div>
              <button
                type="button"
                onClick={async () => {
                  try {
                    const k = await api.createApiKey(session.token, "gateway_ingest");
                    setGeneratedKey(`${k.api_key} (${k.warning})`);
                  } catch (err) {
                    setOpFeedback(`API key error: ${(err as Error).message}`);
                  }
                }}
                className="rounded-full bg-brand px-4 py-2 font-medium text-foreground hover:opacity-90"
              >
                Create Scoped API Key
              </button>
              {generatedKey && <div className="rounded-xl bg-background/70 border border-hairline p-3 font-mono text-glow">{generatedKey}</div>}
            </div>
            <pre className="glass-panel rounded-3xl p-5 font-mono text-xs text-muted-foreground overflow-x-auto">
              Configured Tariffs: {JSON.stringify(tariffs, null, 2)}
            </pre>
          </section>
        )}
      </main>
    </div>
  );
}
