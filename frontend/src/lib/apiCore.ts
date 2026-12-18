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

export function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === "AbortError";
}

function sleepWithAbort(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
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
  confidence_level?: string;
  method_used?: string;
  history_regime?: string;
  model_scope_label?: string | null;
  notes?: string | null;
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

export async function request<T>(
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
  const maxAttempts = method === "GET" ? 2 : 1;
  let lastErr: unknown = null;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    let res: Response;
    try {
      res = await fetch(`${API_BASE_URL}${path}`, {
        ...options,
        credentials: "include",
        headers,
      });
    } catch (err) {
      if (isAbortError(err)) {
        throw err;
      }
      const displayOrigin =
        API_BASE_URL || (typeof window !== "undefined" ? window.location.origin : "same-origin");
      lastErr = new ApiError(0, `Backend unreachable at ${displayOrigin} (${(err as Error).message}).`);
      if (attempt < maxAttempts) {
        await sleepWithAbort(200, options.signal);
        continue;
      }
      throw lastErr;
    }

    if (res.status === 401 && token) window.dispatchEvent(new Event("energix:expired"));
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
      const apiErr = new ApiError(res.status, detail);
      if (method === "GET" && attempt < maxAttempts && (res.status === 502 || res.status === 503 || res.status === 504)) {
        lastErr = apiErr;
        await sleepWithAbort(200, options.signal);
        continue;
      }
      throw apiErr;
    }
    return parsed as T;
  }
  throw lastErr instanceof Error ? lastErr : new ApiError(0, "Request failed.");
}
