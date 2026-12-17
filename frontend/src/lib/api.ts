/**
 * Typed FastAPI client for ENERGIX AI 3.0.
 * Zero mock fallbacks: every endpoint surfaces explicit HTTP or connectivity errors.
 */

export const API_BASE_URL =
  (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL?.replace(/\/+$/, "") ||
  "http://127.0.0.1:8000";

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

export interface ForecastResponse {
  building_id: string;
  run_id: string;
  model_id: string;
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

export interface AnomalyItem {
  timestamp: string;
  severity: string;
  observed_value: number | null;
  expected_value: number | null;
  detection_method: string;
  anomaly_class: string;
  supporting_explanation: string;
  data_quality: string;
  investigation_status: string;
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
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch (err) {
    throw new ApiError(0, `Backend unreachable at ${API_BASE_URL} (${(err as Error).message}).`);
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
  login: (email: string, password: string) =>
    request<{ access_token: string; user: AuthSession["user"] }>("/api/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    }),
  register: (payload: { email: string; password: string; full_name: string; organization_name: string }) =>
    request<{ access_token: string; user: AuthSession["user"] }>("/api/v1/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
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
  generateForecast: (token: string, bid: string) =>
    request<ForecastResponse>(
      "/api/v1/forecast/generate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ building_id: bid }),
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
  getAnomalies: (token: string, bid: string) =>
    request<{ building_id: string; count: number; anomalies: AnomalyItem[] }>(`/api/v1/anomalies/${encodeURIComponent(bid)}`, {}, token),
  getRecommendations: (token: string, bid: string) =>
    request<RecommendationResponse>(`/api/v1/recommendations/${encodeURIComponent(bid)}`, {}, token),
  getDatasets: (token: string) => request<{ datasets: Array<Record<string, unknown>> }>("/api/v1/datasets", {}, token),
  getModels: (token: string) => request<{ models: Array<Record<string, unknown>> }>("/api/v1/models", {}, token),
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
};
