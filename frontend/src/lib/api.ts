import type { ReverseGeocodeResult } from "../types/locationWeather";
import type { EnergyAnalysisJobResponse, EnergyUserDetailsForm } from "../types/energyAnalysis";

/**
 * Typed FastAPI client for ENERGIX AI.
 * Zero mock fallbacks: every endpoint surfaces explicit HTTP or connectivity errors.
 */

const RAW_API_BASE = (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL?.trim();
export const API_BASE_URL =
  !RAW_API_BASE || RAW_API_BASE === "/"
    ? ""
    : RAW_API_BASE.replace(/\/+$/, "");

let _csrfFallback: string | null = null;

export function getCookieValue(name: string): string | null {
  if (typeof document === "undefined" || !document.cookie) return null;
  const target = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(target)) {
      return decodeURIComponent(trimmed.slice(target.length));
    }
  }
  return null;
}

export function getCsrfToken(): string | null {
  return getCookieValue("energix_csrf") || _csrfFallback;
}

export function setCsrfFallback(token: string | null): void {
  _csrfFallback = token;
}

export function cookieSessionKey(user: AuthSession["user"]): string {
  return `cookie:${user.org_id}:${user.id}`;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface AuthSession {
  token: string;
  user: {
    id: string;
    email: string;
    full_name: string;
    org_id: string;
    role: string;
  };
}

export interface V1Building {
  building_id: string;
  organization_id: string;
  display_name: string;
  building_category: string;
  building_subcategory: string | null;
  timezone: string;
  floor_area_m2: number | null;
  model_applicable: boolean;
  forecasting_level: number;
  history_hours: number;
}

export interface ReadingPoint {
  timestamp_utc: string;
  energy_kwh: number;
  average_power_kw: number | null;
  temperature_c: number | null;
  source: string;
  provenance_class: string;
  quality_flag: string;
  revision: number;
}

export interface AnomalyItem {
  id?: number;
  timestamp: string;
  severity: string;
  observed_value: number | null;
  expected_value: number | null;
  detection_method: string;
  anomaly_class: string;
  supporting_explanation: string;
  data_quality: string;
  investigation_status: string;
  resolution_notes?: string | null;
  acknowledged_by?: string | null;
}

export interface ForecastResponse {
  building_id: string;
  run_id: string;
  model_id: string;
  routing_reason?: string;
  version: number;
  forecast_origin_utc: string;
  degraded: boolean;
  status: string;
  points: Array<{
    timestamp_utc: string;
    timestamp_local: string;
    predicted_kwh: number;
    method: string;
  }>;
}

export interface HistoricalCatalogDataset {
  dataset_id: string;
  dataset_name: string;
  source_url: string;
  license: string;
  domain: string;
  sampling_frequency: string;
  energy_unit: string;
  provenance_class: string;
  facility_count: number;
  known_limitations: string;
  facilities: Array<{
    building_id: string;
    site_id: string | null;
    category: string;
    observations: number;
    date_range: string | null;
    license: string | null;
  }>;
}

export interface RecommendationResponse {
  building_id: string;
  building_category: string;
  tariff_summary: {
    tariff_type: string;
    currency: string;
    flat_rate_per_kwh: number;
    peak_rate_per_kwh: number | null;
    offpeak_rate_per_kwh: number | null;
    carbon_factor_kg_per_kwh: number;
    assumption_source: string;
  };
    recommendations: Array<{
      rule_key?: string;
      tracking_status?: string;
      tracking_notes?: string | null;
      title: string;
      domain: string;
      formula: string;
      analysis_window_days: number;
      estimated_energy_saving_kwh: number;
      estimated_daily_saving_kwh: number;
      estimated_cost_saving: number;
      currency: string;
      estimated_co2_kg: number;
      reason: string;
    }>;
  disclaimer: string;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token && !token.startsWith("cookie:")) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const method = (options.method || "GET").toUpperCase();
  if (method === "POST" || method === "PUT" || method === "PATCH" || method === "DELETE") {
    const csrf = getCsrfToken();
    if (csrf && !headers["X-CSRF-Token"]) {
      headers["X-CSRF-Token"] = csrf;
    }
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      credentials: "include",
      headers,
    });
  } catch (err) {
    const displayOrigin =
      API_BASE_URL || (typeof window !== "undefined" ? window.location.origin : "same-origin");
    throw new ApiError(0, `Backend unreachable at ${displayOrigin} (${(err as Error).message}).`);
  }
  const text = await res.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = { detail: text };
    }
  }
  if (!res.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `HTTP ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return parsed as T;
}

export const api = {
  dbHealth: () => request<{ database: string; status: string; buildings: number; readings: number }>("/api/v1/health/db"),
  historicalMetrics: () => request<{ mape: number; baseline_mape: number }>("/metrics"),
  historicalBuildings: () => request<{ buildings: string[]; data_source: string }>("/buildings"),
  historicalForecast: (bid: string) =>
    request<Array<{ timestamp: string; actual_kwh: number | null; predicted_kwh: number }>>(
      `/forecast?building_id=${encodeURIComponent(bid)}`
    ),
  login: async (email: string, password: string) => {
    const res = await request<{ csrf_token?: string; user: AuthSession["user"] }>("/api/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Auth-Transport": "cookie" },
      body: JSON.stringify({ email, password }),
    });
    if (res.csrf_token) setCsrfFallback(res.csrf_token);
    return res;
  },
  register: async (payload: { email: string; password: string; full_name: string; organization_name: string }) => {
    const res = await request<{ csrf_token?: string; user: AuthSession["user"] }>("/api/v1/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Auth-Transport": "cookie" },
      body: JSON.stringify(payload),
    });
    if (res.csrf_token) setCsrfFallback(res.csrf_token);
    return res;
  },
  me: () =>
    request<{
      actor_id: string;
      org_id: string;
      role: string;
      credential_type: string;
      email?: string | null;
      full_name?: string | null;
    }>("/api/v1/auth/me"),
  logout: async (token?: string) => {
    try {
      return await request<{ status: string }>("/api/v1/auth/logout", { method: "POST" }, token);
    } finally {
      setCsrfFallback(null);
    }
  },
  reverseGeocode: (token: string, payload: { latitude: number; longitude: number }) =>
    request<ReverseGeocodeResult>(
      "/api/v1/location/reverse-geocode",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      token
    ),
  listBuildings: (token: string) => request<{ organization_id: string; buildings: V1Building[] }>("/api/v1/buildings", {}, token),
  registerBuilding: (
    token: string,
    payload: {
      building_id: string;
      display_name: string;
      building_category: string;
      timezone: string;
      floor_area_m2?: number;
      sampling_interval_seconds?: number;
    }
  ) =>
    request("/api/v1/buildings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, token),
  getBuildingDetail: (token: string, bid: string) =>
    request<{ building_id: string; eligibility: Record<string, unknown> }>(`/api/v1/buildings/${encodeURIComponent(bid)}`, {}, token),
  classifyBuilding: (token: string, bid: string) =>
    request<Record<string, unknown>>(`/api/v1/buildings/${encodeURIComponent(bid)}/classify`, { method: "POST" }, token),
  listMeters: (token: string, bid?: string) =>
    request<{ meters: Array<Record<string, unknown>> }>(
      bid ? `/api/v1/meters?building_id=${encodeURIComponent(bid)}` : "/api/v1/meters",
      {},
      token
    ),
  registerMeter: (
    token: string,
    payload: { meter_id: string; building_id: string; meter_name: string; sampling_interval_seconds: number; unit: string }
  ) =>
    request("/api/v1/meters", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, token),
  uploadCsv: (token: string, bid: string, csvText: string, isTestData: boolean) =>
    request<{ inserted: number; updated: number; duplicates: number; provenance_class: string }>(
      `/api/v1/readings/csv?building_id=${encodeURIComponent(bid)}&is_test_data=${String(isTestData)}`,
      {
        method: "POST",
        headers: { "Content-Type": "text/csv" },
        body: csvText,
      },
      token
    ),
  getReadings: (token: string, bid: string, limit = 168) =>
    request<{ building_id: string; count: number; readings: ReadingPoint[] }>(
      `/api/v1/readings/${encodeURIComponent(bid)}?limit=${limit}`,
      {},
      token
    ),
  generateForecast: (token: string, bid: string, options: { mode?: "live" | "historical" | "replay"; model_family?: "auto" | "lightgbm" | "xgboost" } = {}) =>
    request<ForecastResponse>(
      "/api/v1/forecast/generate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ building_id: bid, ...options }),
      },
      token
    ),
  latestForecast: (token: string, bid: string) =>
    request<ForecastResponse>(`/api/v1/forecast/${encodeURIComponent(bid)}/latest`, {}, token),
  personalizationStatus: (token: string, bid: string) =>
    request<{ building_id: string; eligibility: Record<string, unknown>; personalized_registry: Record<string, unknown> | null }>(
      `/api/v1/personalization/${encodeURIComponent(bid)}`,
      {},
      token
    ),
  trainPersonalized: (token: string, bid: string) =>
    request<{ job_id: string; status: string }>(`/api/v1/personalization/${encodeURIComponent(bid)}/train`, { method: "POST" }, token),
  rollbackPersonalized: (token: string, bid: string) =>
    request<Record<string, unknown>>(`/api/v1/personalization/${encodeURIComponent(bid)}/rollback`, { method: "POST" }, token),
  getJob: (token: string, jobId: string) =>
    request<Record<string, unknown>>(`/api/v1/jobs/${encodeURIComponent(jobId)}`, {}, token),
  industrialAnalytics: (token: string, bid: string) =>
    request<Record<string, unknown>>(`/api/v1/industrial/${encodeURIComponent(bid)}/analytics`, {}, token),
  getAnomalies: (token: string, bid: string, mode?: string) =>
    request<{ building_id: string; count: number; anomalies: AnomalyItem[] }>(
      mode ? `/api/v1/anomalies/${encodeURIComponent(bid)}?mode=${encodeURIComponent(mode)}` : `/api/v1/anomalies/${encodeURIComponent(bid)}`,
      {},
      token
    ),
  updateAnomalyStatus: (
    token: string,
    bid: string,
    anomalyId: number,
    payload: { investigation_status: "open" | "acknowledged" | "resolved" | "dismissed"; resolution_notes?: string }
  ) =>
    request<Record<string, unknown>>(
      `/api/v1/anomalies/${encodeURIComponent(bid)}/${anomalyId}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      token
    ),
  getRecommendations: (token: string, bid: string, mode?: string) =>
    request<RecommendationResponse>(
      mode ? `/api/v1/recommendations/${encodeURIComponent(bid)}?mode=${encodeURIComponent(mode)}` : `/api/v1/recommendations/${encodeURIComponent(bid)}`,
      {},
      token
    ),
  updateRecommendationStatus: (
    token: string,
    bid: string,
    payload: { rule_key: string; status: "open" | "in_progress" | "implemented" | "dismissed"; notes?: string }
  ) =>
    request<Record<string, unknown>>(
      `/api/v1/recommendations/${encodeURIComponent(bid)}/status`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      token
    ),
  getDatasets: (token: string) => request<{ datasets: Array<Record<string, unknown>> }>("/api/v1/datasets", {}, token),
  historicalCatalog: (token: string) =>
    request<{ datasets: HistoricalCatalogDataset[]; external_blocked: Array<{ dataset_id: string; dataset_name: string; status: string; reason: string }>; canonical_archive_available: boolean }>(
      "/api/v1/datasets/historical-catalog",
      {},
      token
    ),
  historicalImport: (
    token: string,
    payload: {
      dataset_id: string;
      source_building_id: string;
      target_building_id?: string;
      display_name?: string;
      limit_hours?: number;
      dry_run: boolean;
    }
  ) =>
    request<Record<string, unknown>>(
      "/api/v1/datasets/historical-import",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      token
    ),
  probeGateway: (token: string, payload: { protocol: "http_json" | "mqtt_tcp" | "modbus_tcp"; endpoint: string; timeout_s?: number }) =>
    request<{ protocol: string; endpoint: string; reachable: boolean; status: string; detail: string }>(
      "/api/v1/meters/gateway-probe",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      token
    ),
  getModels: (token: string) => request<{ models: Array<Record<string, unknown>> }>("/api/v1/models", {}, token),
  modelsComparison: (token: string) => request<Record<string, unknown>>("/api/v1/models/comparison", {}, token),
  listJobs: (token: string) => request<{ jobs: Array<Record<string, unknown>> }>("/api/v1/jobs", {}, token),
  getReport: (token: string, bid: string, params: { report_type?: string; mode?: string; start?: string; end?: string }) => {
    const qs = new URLSearchParams();
    if (params.report_type) qs.set("report_type", params.report_type);
    if (params.mode) qs.set("mode", params.mode);
    if (params.start) qs.set("start", params.start);
    if (params.end) qs.set("end", params.end);
    return request<Record<string, unknown>>(`/api/v1/reports/${encodeURIComponent(bid)}?${qs.toString()}`, {}, token);
  },
  downloadReportExport: async (
    token: string,
    bid: string,
    params: { format: "csv" | "html"; report_type?: string; mode?: string; start?: string; end?: string }
  ) => {
    const qs = new URLSearchParams({ format: params.format });
    if (params.report_type) qs.set("report_type", params.report_type);
    if (params.mode) qs.set("mode", params.mode);
    if (params.start) qs.set("start", params.start);
    if (params.end) qs.set("end", params.end);
    const headers: Record<string, string> = {};
    if (token && !token.startsWith("cookie:")) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const res = await fetch(`${API_BASE_URL}/api/v1/reports/${encodeURIComponent(bid)}/export?${qs.toString()}`, {
      credentials: "include",
      headers,
    });
    if (!res.ok) throw new ApiError(res.status, await res.text());
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `energix-report-${bid}.${params.format}`;
    a.click();
    URL.revokeObjectURL(url);
  },
  realtimeStatus: (mode: "live" | "replay" = "live") => request<Record<string, unknown>>(`/status?mode=${mode}`),
  realtimeRollingMetrics: (mode: "live" | "replay" = "replay") => request<Record<string, unknown>>(`/metrics/rolling?mode=${mode}`),
  replayStatus: () => request<Record<string, unknown>>("/replay/status"),
  replayControl: (action: "start" | "pause" | "resume" | "step" | "reset", apiKey: string, payload?: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/replay/${action}`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiKey ? { "X-API-Key": apiKey } : {}),
        },
        body: payload ? JSON.stringify(payload) : undefined,
      }
    ),
  promoteModel: (token: string, modelId: string) =>
    request<Record<string, unknown>>(`/api/v1/models/${encodeURIComponent(modelId)}/promote`, { method: "POST" }, token),
  getTariffs: (token: string) => request<{ tariffs: Array<Record<string, unknown>> }>("/api/v1/tariffs", {}, token),
  saveTariff: (token: string, payload: Record<string, unknown>) =>
    request("/api/v1/tariffs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, token),
  createApiKey: (token: string, name: string) =>
    request<{ id: string; key_prefix: string; api_key: string; warning: string }>(
      "/api/v1/auth/api-keys",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      },
      token
    ),
  nilmEligibility: (token: string, bid: string) =>
    request<{
      building_id: string;
      eligible: boolean;
      status_code: string;
      building_domain: string;
      sampling_interval_seconds: number;
      reasons: string[];
      provenance_disclosure: string;
    }>(`/api/v1/nilm/eligibility/${encodeURIComponent(bid)}`, {}, token),
  nilmLatest: (token: string, bid: string) =>
    request<Record<string, unknown>>(`/api/v1/nilm/latest/${encodeURIComponent(bid)}`, {}, token),
  nilmMetrics: (token: string) =>
    request<Record<string, unknown>>("/api/v1/nilm/metrics", {}, token),
  listAppliances: (token: string, bid?: string) =>
    request<{
      appliances: Array<Record<string, unknown>>;
      supported_catalog: Array<Record<string, unknown>>;
    }>(bid ? `/api/v1/appliances?building_id=${encodeURIComponent(bid)}` : "/api/v1/appliances", {}, token),
  registerAppliance: (
    token: string,
    payload: { building_id: string; appliance_type_code: string; name: string; rated_power_w?: number }
  ) =>
    request<Record<string, unknown>>("/api/v1/appliances", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, token),
  fetchUciBenchmarkStream: (token: string, minutes = 180) =>
    request<{
      dataset_id: string;
      is_real_external_dataset: boolean;
      is_live_campus_meter: boolean;
      unit: string;
      sampling_interval_seconds: number;
      readings: Array<{ timestamp_utc: string; value: number }>;
    }>(`/api/v1/nilm/uci-benchmark-stream?minutes=${minutes}`, {}, token),
  runNilmInference: (
    token: string,
    payload: {
      building_id: string;
      unit?: string;
      sampling_interval_seconds?: number;
      readings?: Array<{ timestamp_utc: string; value: number }>;
    }
  ) =>
    request<Record<string, unknown>>("/api/v1/nilm/inference", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, token),
  analyzeEnergy: (token: string, details: EnergyUserDetailsForm, file: File, asyncMode = true) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("full_name", details.fullName);
    fd.append("email", details.email);
    fd.append("building_type", details.buildingType);
    fd.append("occupants", String(details.occupants));
    fd.append("area_sqft", String(details.areaSqft));
    fd.append("location", details.location);
    fd.append("tariff_inr_per_kwh", String(details.tariffInrPerKwh));
    fd.append("monthly_budget_inr", String(details.monthlyBudgetInr));
    return request<EnergyAnalysisJobResponse>(
      `/api/v1/energy/analyze?async_mode=${asyncMode ? "true" : "false"}`,
      { method: "POST", body: fd },
      token
    );
  },
  getEnergyAnalysisJob: (token: string, jobId: string) =>
    request<EnergyAnalysisJobResponse>(`/api/v1/energy/analyze/${encodeURIComponent(jobId)}`, {}, token),
  fetchEnergySampleCsv: async (token: string, kind: "hourly" | "residential_1min"): Promise<File> => {
    const headers: Record<string, string> = {};
    if (token && !token.startsWith("cookie:")) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const res = await fetch(`${API_BASE_URL}/api/v1/energy/sample-csv?kind=${encodeURIComponent(kind)}`, {
      credentials: "include",
      headers,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const j = (await res.json()) as { detail?: string };
        if (j?.detail) msg = j.detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, msg);
    }
    const text = await res.text();
    const fname = kind === "residential_1min" ? "sample_residential_1min_uci.csv" : "sample_hourly_building.csv";
    return new File([text], fname, { type: "text/csv" });
  },
};
