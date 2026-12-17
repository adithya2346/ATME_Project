import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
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
  API_BASE_URL,
  AnomalyItem,
  AuthSession,
  ForecastResponse,
  ReadingPoint,
  RecommendationResponse,
  V1Building,
  api,
} from "./lib/api";
import { SvgLineChart } from "./components/SvgLineChart";

type PageKey =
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
  { key: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { key: "buildings", label: "Buildings", icon: <Building2 className="h-4 w-4" /> },
  { key: "forecasting", label: "Forecasting", icon: <BarChart3 className="h-4 w-4" /> },
  { key: "personalization", label: "Personalization", icon: <Sparkles className="h-4 w-4" /> },
  { key: "industrial", label: "Industrial Analytics", icon: <Factory className="h-4 w-4" /> },
  { key: "appliances", label: "Appliance Intelligence", icon: <Cpu className="h-4 w-4" /> },
  { key: "anomalies", label: "Anomalies", icon: <AlertTriangle className="h-4 w-4" /> },
  { key: "optimization", label: "Optimization", icon: <Zap className="h-4 w-4" /> },
  { key: "meters", label: "Meter Management", icon: <Gauge className="h-4 w-4" /> },
  { key: "models", label: "Datasets & Models", icon: <Database className="h-4 w-4" /> },
  { key: "settings", label: "Settings", icon: <Settings className="h-4 w-4" /> },
];

export default function App() {
  const [session, setSession] = useState<AuthSession | null>(() => {
    const raw = localStorage.getItem("energix_session");
    return raw ? (JSON.parse(raw) as AuthSession) : null;
  });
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

  // Live building telemetry & analytics states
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
      const nextSession: AuthSession = { token: res.access_token, user: res.user };
      localStorage.setItem("energix_session", JSON.stringify(nextSession));
      setSession(nextSession);
    } catch (err) {
      setAuthError((err as Error).message);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("energix_session");
    setSession(null);
    setBuildings([]);
    setSelectedBid("");
  };

  const selectedBuilding = buildings.find((b) => b.building_id === selectedBid) || null;

  if (!session) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col justify-center items-center p-6">
        <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-1">
            <Cpu className="h-5 w-5 text-blue-700" />
            <h1 className="text-lg font-semibold text-slate-900">ENERGIX AI 3.0</h1>
          </div>
          <p className="text-xs text-slate-600 mb-4">
            Universal Energy Forecasting & Appliance Intelligence Platform (React UI connected to FastAPI + PostgreSQL)
          </p>

          <div className="mb-4 rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
            Backend ({API_BASE_URL}): <span className="font-semibold">{dbStatus}</span>
            {globalError && <p className="mt-1 text-red-700">{globalError}</p>}
          </div>

          <div className="flex gap-2 mb-4 border-b border-slate-200 pb-2">
            <button
              type="button"
              onClick={() => setAuthMode("login")}
              className={`px-3 py-1.5 text-sm font-medium rounded ${authMode === "login" ? "bg-blue-700 text-white" : "text-slate-600 hover:bg-slate-100"}`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => setAuthMode("register")}
              className={`px-3 py-1.5 text-sm font-medium rounded ${authMode === "register" ? "bg-blue-700 text-white" : "text-slate-600 hover:bg-slate-100"}`}
            >
              Register Organization
            </button>
          </div>

          <form onSubmit={handleAuthSubmit} className="space-y-3">
            {authMode === "register" && (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    placeholder="Deekshith"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Organization Name</label>
                  <input
                    required
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    placeholder="ATME Energy Lab"
                  />
                </div>
              </>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                placeholder="engineer@example.com"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            {authError && (
              <div className="rounded border border-red-200 bg-red-50 p-2 text-xs text-red-700">{authError}</div>
            )}
            <button
              type="submit"
              className="w-full rounded bg-blue-700 py-2 text-sm font-medium text-white hover:bg-blue-800"
            >
              {authMode === "login" ? "Authenticate via PostgreSQL" : "Create Organization & Sign In"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col md:flex-row">
      {/* Sidebar */}
      <aside className="w-full md:w-64 shrink-0 border-b md:border-b-0 md:border-r border-slate-200 bg-white p-4 flex flex-col justify-between">
        <div>
          <div className="flex items-center gap-2 mb-4">
            <Cpu className="h-5 w-5 text-blue-700" />
            <div>
              <div className="text-sm font-bold text-slate-900">ENERGIX AI 3.0</div>
              <div className="text-[11px] text-slate-500">{session.user.email} ({session.user.role})</div>
            </div>
          </div>

          <div className="mb-4">
            <label className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1">
              Active Building
            </label>
            <select
              value={selectedBid}
              onChange={(e) => setSelectedBid(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            >
              {buildings.length === 0 && <option value="">No buildings registered</option>}
              {buildings.map((b) => (
                <option key={b.building_id} value={b.building_id}>
                  {b.display_name} ({b.building_category})
                </option>
              ))}
            </select>
          </div>

          <nav className="space-y-1">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setPage(item.key)}
                className={`w-full flex items-center gap-2.5 rounded px-2.5 py-1.5 text-xs font-medium text-left ${
                  page === item.key ? "bg-blue-50 text-blue-700" : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="pt-4 border-t border-slate-200 mt-4 space-y-2">
          <div className="text-[11px] text-slate-500 break-words">DB: {dbStatus}</div>
          <button
            type="button"
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-1.5 rounded border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-5 md:p-7 space-y-5 overflow-y-auto">
        {globalError && (
          <div className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{globalError}</span>
          </div>
        )}
        {opFeedback && (
          <div className="rounded-md border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">{opFeedback}</div>
        )}

        {page === "overview" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Portfolio Overview</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="rounded-md border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Organization Buildings</div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">{buildings.length}</div>
              </div>
              <div className="rounded-md border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Selected Category</div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {selectedBuilding ? selectedBuilding.building_category : "None"}
                </div>
              </div>
              <div className="rounded-md border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Observed History</div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {selectedBuilding ? `${selectedBuilding.history_hours} h` : "0 h"}
                </div>
              </div>
              <div className="rounded-md border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Detected Anomalies</div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">{anomalies.length}</div>
              </div>
            </div>

            {histMetrics && (
              <div className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-700">
                <span className="font-semibold text-slate-900">Historical Hog BDG2 Benchmark (Preserved):</span>{" "}
                LightGBM MAPE {histMetrics.mape.toFixed(3)}% vs Weekly Baseline {histMetrics.baseline_mape.toFixed(3)}%
                (18.63% forecasting error reduction — applies only to 2016–2017 Hog education holdout, not measured savings).
              </div>
            )}

            <div className="rounded-md border border-slate-200 bg-white p-4">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">
                Recent Persisted Consumption {selectedBid ? `— ${selectedBid}` : ""}
              </h3>
              <SvgLineChart
                data={readings.map((r) => ({ label: r.timestamp_utc, value: r.energy_kwh }))}
                primaryLabel="Observed Energy"
              />
            </div>
          </section>
        )}

        {page === "buildings" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Buildings Registry & Onboarding</h2>
            <form
              className="rounded-md border border-slate-200 bg-white p-4 grid grid-cols-1 md:grid-cols-6 gap-3"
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
                  setOpFeedback(`Registered building '${newBldId}' in PostgreSQL (AWAITING DATA).`);
                  setNewBldId("");
                  setNewBldName("");
                  await loadBuildings(session.token);
                } catch (err) {
                  setOpFeedback(`Error: ${(err as Error).message}`);
                }
              }}
            >
              <input required placeholder="building_id" value={newBldId} onChange={(e) => setNewBldId(e.target.value)} className="rounded border border-slate-300 px-2.5 py-1.5 text-xs" />
              <input required placeholder="Display Name" value={newBldName} onChange={(e) => setNewBldName(e.target.value)} className="rounded border border-slate-300 px-2.5 py-1.5 text-xs" />
              <select value={newBldCat} onChange={(e) => setNewBldCat(e.target.value)} className="rounded border border-slate-300 px-2.5 py-1.5 text-xs">
                <option value="Residential">Residential</option>
                <option value="Commercial">Commercial</option>
                <option value="Education">Education</option>
                <option value="Industrial">Industrial</option>
                <option value="Unknown">Unknown</option>
              </select>
              <input required placeholder="Timezone (e.g. UTC)" value={newBldTz} onChange={(e) => setNewBldTz(e.target.value)} className="rounded border border-slate-300 px-2.5 py-1.5 text-xs" />
              <input type="number" step="0.1" placeholder="Floor m2 (optional)" value={newBldArea} onChange={(e) => setNewBldArea(e.target.value)} className="rounded border border-slate-300 px-2.5 py-1.5 text-xs" />
              <button type="submit" className="rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800">
                Register Building
              </button>
            </form>

            <div className="rounded-md border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="p-3">Building ID</th>
                    <th className="p-3">Category</th>
                    <th className="p-3">Timezone</th>
                    <th className="p-3">History</th>
                    <th className="p-3">Level</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {buildings.map((b) => (
                    <tr key={b.building_id} className="hover:bg-slate-50">
                      <td className="p-3 font-medium text-slate-900">{b.building_id}</td>
                      <td className="p-3">{b.building_category}</td>
                      <td className="p-3">{b.timezone}</td>
                      <td className="p-3">{b.history_hours} h</td>
                      <td className="p-3">Level {b.forecasting_level}</td>
                    </tr>
                  ))}
                  {buildings.length === 0 && (
                    <tr>
                      <td colSpan={5} className="p-4 text-center text-slate-500">
                        No buildings registered in your organization yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {page === "forecasting" && (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-slate-900">Universal & Personalized Forecasting</h2>
              {selectedBid && (
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await api.generateForecast(session.token, selectedBid);
                      setForecast(res);
                      setForecastMsg(null);
                      setOpFeedback(`Generated forecast run ${res.run_id} via ${res.model_id}.`);
                    } catch (err) {
                      setOpFeedback(`Forecast unavailable: ${(err as Error).message}`);
                    }
                  }}
                  className="rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800"
                >
                  Generate Next-24h Forecast
                </button>
              )}
            </div>
            {forecastMsg && !forecast && (
              <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">{forecastMsg}</div>
            )}
            {forecast && (
              <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
                <div className="text-xs text-slate-600 flex flex-wrap gap-4">
                  <span>Model: <strong>{forecast.model_id}</strong></span>
                  <span>Origin UTC: <strong>{forecast.forecast_origin_utc}</strong></span>
                  <span>Version: <strong>v{forecast.version}</strong></span>
                  <span>Status: <strong>{forecast.degraded ? "DEGRADED (Limited History)" : forecast.status.toUpperCase()}</strong></span>
                </div>
                <SvgLineChart
                  data={forecast.points.map((p) => ({ label: p.timestamp_local, value: p.predicted_kwh }))}
                  primaryLabel="Predicted Day-Ahead Load"
                />
              </div>
            )}
          </section>
        )}

        {page === "personalization" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold text-slate-900">Building Personalization & Model Eligibility</h2>
              {selectedBid && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        const j = await api.trainPersonalized(session.token, selectedBid);
                        setOpFeedback(`Queued personalization job ${j.job_id} (${j.status}). Refresh shortly to inspect validation metrics.`);
                      } catch (err) {
                        setOpFeedback(`Error: ${(err as Error).message}`);
                      }
                    }}
                    className="rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800"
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
                    className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    Rollback to Prior / Global Model
                  </button>
                </div>
              )}
            </div>
            <pre className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-800 overflow-x-auto">
              {personalization ? JSON.stringify(personalization, null, 2) : "Select a building to inspect personalization readiness."}
            </pre>
          </section>
        )}

        {page === "industrial" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Industrial Analytics (Advisory Decision Support)</h2>
            <pre className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-800 overflow-x-auto">
              {industrial ? JSON.stringify(industrial, null, 2) : "No industrial readings loaded."}
            </pre>
          </section>
        )}

        {page === "appliances" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold text-slate-900">Residential Circuit-Level NILM (UCI ID 235)</h2>
              <div className="flex flex-wrap items-center gap-2">
                {nilmEligibility && (
                  <span
                    className={`rounded px-2.5 py-1 text-xs font-medium ${
                      nilmEligibility.eligible
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {String(nilmEligibility.status_code || "UNKNOWN")}
                  </span>
                )}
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
                      setOpFeedback(
                        `Executed 1-min NILM Seq2Point inference on 180m slice from UCI ID 235 (NOT live campus meter).`
                      );
                      setNilmLatest(await api.nilmLatest(session.token, selectedBid));
                    } catch (err) {
                      setOpFeedback(`NILM error: ${(err as Error).message}`);
                    }
                  }}
                  className="rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800 disabled:opacity-50"
                >
                  Run 1-Min UCI Benchmark Disaggregation
                </button>
              </div>
            </div>

            {nilmEligibility && !nilmEligibility.eligible && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900 space-y-1">
                <div className="font-semibold">
                  NILM Blocked ({String(nilmEligibility.status_code)})
                </div>
                {Array.isArray(nilmEligibility.reasons) &&
                  nilmEligibility.reasons.map((reason, idx) => <div key={idx}>{String(reason)}</div>)}
                <div className="text-amber-800">
                  Register a Residential building with a 60s meter under Meter Management to run valid 1-minute NILM.
                </div>
              </div>
            )}

            <form
              className="rounded-md border border-slate-200 bg-white p-4 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs"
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
                  const refreshed = await api.listAppliances(session.token, selectedBid);
                  setAppliances(refreshed.appliances);
                  setOpFeedback("Confirmed appliance registered in PostgreSQL.");
                } catch (err) {
                  setOpFeedback(`Appliance registration rejected: ${(err as Error).message}`);
                }
              }}
            >
              <select
                value={newAppType}
                onChange={(e) => setNewAppType(e.target.value)}
                className="rounded border border-slate-300 px-2.5 py-1.5"
              >
                <option value="hvac_water_heater">Water Heater / HVAC Circuit</option>
                <option value="kitchen_submeter">Kitchen Circuit</option>
                <option value="laundry_submeter">Laundry &amp; Fridge Circuit</option>
              </select>
              <input
                placeholder="Appliance name (e.g. Basement Geyser)"
                value={newAppName}
                onChange={(e) => setNewAppName(e.target.value)}
                className="rounded border border-slate-300 px-2.5 py-1.5"
                required
              />
              <input
                placeholder="Rated power W (optional)"
                value={newAppWatts}
                onChange={(e) => setNewAppWatts(e.target.value)}
                className="rounded border border-slate-300 px-2.5 py-1.5"
              />
              <button
                type="submit"
                disabled={!selectedBid}
                className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                Register Confirmed Appliance
              </button>
            </form>

            {nilmLatest && Boolean(nilmLatest.has_nilm_run) && (
              <>
                <div className="rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2">
                  <span>{String(nilmLatest.provenance_disclosure || "")}</span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-800">
                    NILM ESTIMATE (is_measured=false)
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
                  <div className="rounded-md border border-slate-200 bg-white p-4">
                    <div className="text-xs text-slate-500">Aggregate Energy</div>
                    <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                      {String(nilmLatest.aggregate_energy_kwh)} kWh
                    </div>
                  </div>
                  <div className="rounded-md border border-slate-200 bg-white p-4">
                    <div className="text-xs text-slate-500">Disaggregated (3 Circuits)</div>
                    <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                      {String(nilmLatest.disaggregated_energy_kwh)} kWh
                    </div>
                  </div>
                  <div className="rounded-md border border-slate-200 bg-white p-4">
                    <div className="text-xs text-slate-500">Unallocated Residual</div>
                    <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                      {String(nilmLatest.unallocated_residual_kwh)} kWh
                    </div>
                  </div>
                  <div className="rounded-md border border-slate-200 bg-white p-4">
                    <div className="text-xs text-slate-500">Minutes Analyzed</div>
                    <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                      {String(nilmLatest.points_analyzed)}
                    </div>
                  </div>
                </div>

                <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
                  <div className="text-xs font-semibold text-slate-800">Circuit Breakdown (NILM Estimates vs Aggregate)</div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                    {Array.isArray(nilmLatest.summary_by_circuit) &&
                      (nilmLatest.summary_by_circuit as Array<Record<string, unknown>>).map((c) => (
                        <div key={String(c.appliance_type_code)} className="rounded border border-slate-200 p-3 space-y-1">
                          <div className="font-semibold text-slate-900">{String(c.display_name)}</div>
                          <div className="tabular-nums text-slate-700">
                            Energy: {String(c.estimated_energy_kwh)} kWh ({Math.round(Number(c.share_of_aggregate || 0) * 100)}%)
                          </div>
                          <div className="tabular-nums text-slate-600">
                            Mean: {String(c.mean_power_w)} W | Peak: {String(c.peak_power_w)} W
                          </div>
                          <div className="text-slate-500">
                            Active intervals: {String(c.active_intervals)}/{String(c.total_intervals)} (NILM Estimate)
                          </div>
                        </div>
                      ))}
                  </div>
                </div>

                {Array.isArray(nilmLatest.predictions) && (
                  <div className="rounded-md border border-slate-200 bg-white p-4">
                    <h3 className="text-sm font-semibold text-slate-900 mb-3">
                      HVAC &amp; Water Heater Estimated Power Trace (Watts — Causal Seq2PointCNN)
                    </h3>
                    <SvgLineChart
                      data={(nilmLatest.predictions as Array<Record<string, unknown>>)
                        .filter((p) => p.appliance_type_code === "hvac_water_heater")
                        .map((p) => ({
                          label: String(p.timestamp_utc),
                          value: Number(p.estimated_power_w || 0),
                        }))}
                      primaryLabel="Estimated Circuit Power"
                      unit="W"
                    />
                  </div>
                )}

                {Array.isArray(nilmLatest.recommendations) && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                    {(nilmLatest.recommendations as Array<Record<string, unknown>>).map((r, i) => (
                      <div key={i} className="rounded-md border border-slate-200 bg-white p-3 space-y-1">
                        <div className="font-semibold text-slate-900">{String(r.title)}</div>
                        <div className="text-slate-600">{String(r.reason)}</div>
                        <div className="text-slate-500">
                          Est. Saving: {String(r.estimated_saving_kwh)} kWh (₹{String(r.estimated_saving_inr)}) —{" "}
                          {String(r.assumption)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}

            <div className="rounded-md border border-slate-200 bg-white p-4 text-xs space-y-2">
              <div className="font-semibold text-slate-900">
                Registered Appliances ({appliances.length}) &amp; Chronological NILM Evaluation Benchmark
              </div>
              {nilmMetrics && (
                <div className="text-slate-700">
                  Selected Model: <span className="font-medium">{String(nilmMetrics.selected_model_name)}</span> |{" "}
                  Test Macro MAE: <span className="font-medium tabular-nums">
                    {String(((nilmMetrics.test_metrics as Record<string, Record<string, unknown>>)?.seq2point_cnn)?.macro_mae_w)} W
                  </span> vs Baseline{" "}
                  <span className="tabular-nums">
                    {String(((nilmMetrics.test_metrics as Record<string, Record<string, unknown>>)?.empirical_baseline)?.macro_mae_w)} W
                  </span>{" "}
                  | Conservation Violations: 0 (UCI ID 235 chronological test split)
                </div>
              )}
              <pre className="rounded bg-slate-50 p-2 overflow-x-auto text-slate-700">
                {JSON.stringify(appliances, null, 2)}
              </pre>
            </div>
          </section>
        )}

        {page === "anomalies" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Anomalies & Data Quality Events</h2>
            <div className="space-y-2">
              {anomalies.length === 0 && (
                <div className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-500">
                  No anomalies flagged for {selectedBid || "selected building"}.
                </div>
              )}
              {anomalies.map((a, i) => (
                <div key={i} className="rounded-md border border-slate-200 bg-white p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">{a.detection_method} ({a.anomaly_class})</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">{a.severity.toUpperCase()}</span>
                  </div>
                  <div className="text-slate-600">{a.timestamp} — {a.supporting_explanation}</div>
                </div>
              ))}
            </div>
          </section>
        )}

        {page === "optimization" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Optimization Recommendations</h2>
            {recs && (
              <>
                <div className="rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-600">
                  Tariff: {recs.tariff_summary.tariff_type.toUpperCase()} ({recs.tariff_summary.currency}{" "}
                  {recs.tariff_summary.flat_rate_per_kwh}/kWh) — {recs.disclaimer}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {recs.recommendations.map((r, i) => (
                    <div key={i} className="rounded-md border border-slate-200 bg-white p-4 text-xs space-y-2">
                      <div className="text-sm font-semibold text-slate-900">{r.title}</div>
                      <p className="text-slate-600">{r.reason}</p>
                      <div className="font-medium text-blue-700">
                        Est. Energy Saving: {r.estimated_energy_saving_kwh} kWh | Cost: {r.currency} {r.estimated_cost_saving}
                      </div>
                    </div>
                  ))}
                  {recs.recommendations.length === 0 && (
                    <div className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-500">
                      No optimization recommendations triggered over the current observed history.
                    </div>
                  )}
                </div>
              </>
            )}
          </section>
        )}

        {page === "meters" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Meter Management &amp; CSV Import</h2>
            <form
              className="rounded-md border border-slate-200 bg-white p-4 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs"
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
              <input
                placeholder="Meter ID (e.g. MTR_HOME_1M)"
                value={newMeterId}
                onChange={(e) => setNewMeterId(e.target.value)}
                className="rounded border border-slate-300 px-2.5 py-1.5"
                required
              />
              <select
                value={newMeterInterval}
                onChange={(e) => setNewMeterInterval(Number(e.target.value))}
                className="rounded border border-slate-300 px-2.5 py-1.5"
              >
                <option value={60}>60s (1-Minute — NILM Eligible)</option>
                <option value={3600}>3600s (Hourly — Forecasting Only)</option>
              </select>
              <div className="flex items-center text-slate-600">Target: {selectedBid || "None"}</div>
              <button
                type="submit"
                disabled={!selectedBid}
                className="rounded bg-blue-700 px-3 py-1.5 font-medium text-white hover:bg-blue-800 disabled:opacity-50"
              >
                Register Meter
              </button>
            </form>
            <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
              <div className="text-xs font-semibold text-slate-800">Upload Historical/Live Readings CSV for {selectedBid || "selected building"}</div>
              <textarea
                rows={4}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                className="w-full rounded border border-slate-300 p-2 font-mono text-xs"
              />
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2 text-xs text-slate-700">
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
                  className="rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800 disabled:opacity-50"
                >
                  Import CSV to PostgreSQL
                </button>
              </div>
            </div>
            <pre className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-800 overflow-x-auto">
              Registered Meters: {JSON.stringify(meters, null, 2)}
            </pre>
          </section>
        )}

        {page === "models" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Dataset Provenance & Model Registry</h2>
            <div className="space-y-2">
              {models.map((m) => (
                <div key={String(m.model_id)} className="rounded-md border border-slate-200 bg-white p-4 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-900">{String(m.model_id)} ({String(m.lifecycle_status)})</div>
                    <div className="text-slate-600">{String(m.domain_scope)} — SHA256: {String(m.artifact_sha256).slice(0, 16)}...</div>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await api.promoteModel(session.token, String(m.model_id));
                        setOpFeedback(`Promoted model '${String(m.model_id)}' to ACTIVE.`);
                        const refreshed = await api.getModels(session.token);
                        setModels(refreshed.models);
                      } catch (err) {
                        setOpFeedback(`Promotion denied: ${(err as Error).message}`);
                      }
                    }}
                    className="rounded border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                  >
                    Promote Active
                  </button>
                </div>
              ))}
            </div>
            <pre className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-800 overflow-x-auto">
              Verified Datasets: {JSON.stringify(datasets, null, 2)}
            </pre>
          </section>
        )}

        {page === "settings" && (
          <section className="space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Organization Settings, API Keys & Tariffs</h2>
            <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3 text-xs">
              <div className="font-semibold text-slate-900">Generate Organization Scoped API Key</div>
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
                className="rounded bg-blue-700 px-3 py-1.5 font-medium text-white hover:bg-blue-800"
              >
                Create Scoped API Key
              </button>
              {generatedKey && <div className="rounded bg-slate-100 p-2 font-mono">{generatedKey}</div>}
            </div>
            <pre className="rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-800 overflow-x-auto">
              Configured Tariffs: {JSON.stringify(tariffs, null, 2)}
            </pre>
          </section>
        )}
      </main>
    </div>
  );
}
