import type { NormalizedWeather } from "../types/locationWeather";

export const OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast";
export const OPEN_METEO_ATTRIBUTION = "Weather data by Open-Meteo.com";
export const OPEN_METEO_HOMEPAGE = "https://open-meteo.com";
export const OPEN_METEO_LICENSE = "CC BY 4.0";

export const WEATHER_CACHE_TTL_MS = 10 * 60 * 1000; // 10 minutes
export const WEATHER_MAX_STALE_AGE_MS = 60 * 60 * 1000; // 60 minutes maximum stale window
export const WEATHER_REFRESH_COOLDOWN_MS = 30 * 1000; // 30 seconds manual refresh cooldown
export const WEATHER_REQUEST_TIMEOUT_MS = 8_000;
export const WEATHER_MAX_RETRIES = 1;
export const WEATHER_CACHE_MAX_ENTRIES = 20;

export const WEATHER_VARIABLES: ReadonlyArray<string> = [
  "temperature_2m",
  "relative_humidity_2m",
  "apparent_temperature",
  "precipitation",
  "rain",
  "weather_code",
  "cloud_cover",
  "wind_speed_10m",
  "wind_direction_10m",
];

// Official WMO weather interpretation codes (Open-Meteo documentation)
export const WMO_CODE_MAP: Readonly<
  Record<number, { label: string; iconKey: string }>
> = {
  0: { label: "Clear sky", iconKey: "clear" },
  1: { label: "Mainly clear", iconKey: "partly_cloudy" },
  2: { label: "Partly cloudy", iconKey: "partly_cloudy" },
  3: { label: "Overcast", iconKey: "cloudy" },
  45: { label: "Fog", iconKey: "fog" },
  48: { label: "Depositing rime fog", iconKey: "fog" },
  51: { label: "Light drizzle", iconKey: "drizzle" },
  53: { label: "Moderate drizzle", iconKey: "drizzle" },
  55: { label: "Dense drizzle", iconKey: "drizzle" },
  56: { label: "Light freezing drizzle", iconKey: "sleet" },
  57: { label: "Dense freezing drizzle", iconKey: "sleet" },
  61: { label: "Slight rain", iconKey: "rain" },
  63: { label: "Moderate rain", iconKey: "rain" },
  65: { label: "Heavy rain", iconKey: "rain_heavy" },
  66: { label: "Light freezing rain", iconKey: "sleet" },
  67: { label: "Heavy freezing rain", iconKey: "sleet" },
  71: { label: "Slight snow fall", iconKey: "snow" },
  73: { label: "Moderate snow fall", iconKey: "snow" },
  75: { label: "Heavy snow fall", iconKey: "snow" },
  77: { label: "Snow grains", iconKey: "snow" },
  80: { label: "Slight rain showers", iconKey: "showers" },
  81: { label: "Moderate rain showers", iconKey: "showers" },
  82: { label: "Violent rain showers", iconKey: "rain_heavy" },
  85: { label: "Slight snow showers", iconKey: "snow" },
  86: { label: "Heavy snow showers", iconKey: "snow" },
  95: { label: "Thunderstorm", iconKey: "thunderstorm" },
  96: { label: "Thunderstorm with slight hail", iconKey: "thunderstorm" },
  99: { label: "Thunderstorm with heavy hail", iconKey: "thunderstorm" },
};

const COMPASS_16 = [
  "N",
  "NNE",
  "NE",
  "ENE",
  "E",
  "ESE",
  "SE",
  "SSE",
  "S",
  "SSW",
  "SW",
  "WSW",
  "W",
  "WNW",
  "NW",
  "NNW",
] as const;

export function roundCoordinate2(coord: number): number {
  if (!Number.isFinite(coord)) {
    throw new WeatherServiceError(
      "INVALID_COORDINATES",
      "Coordinate must be a finite number.",
    );
  }
  const rounded = Math.round(coord * 100) / 100;
  return Object.is(rounded, -0) ? 0 : rounded;
}

export function makeWeatherCacheKey(
  latitude: number,
  longitude: number,
): string {
  const lat = roundCoordinate2(latitude);
  const lng = roundCoordinate2(longitude);
  return `${lat.toFixed(2)},${lng.toFixed(2)}`;
}

export function mapWmoCode(rawCode: unknown): {
  code: number | null;
  label: string;
  iconKey: string;
} {
  if (typeof rawCode !== "number" || !Number.isInteger(rawCode)) {
    return { code: null, label: "Conditions unavailable", iconKey: "unknown" };
  }
  const found = WMO_CODE_MAP[rawCode];
  if (!found) {
    return { code: null, label: "Conditions unavailable", iconKey: "unknown" };
  }
  return { code: rawCode, label: found.label, iconKey: found.iconKey };
}

export function degreesToCompass(deg: unknown): string | null {
  if (
    typeof deg !== "number" ||
    !Number.isFinite(deg) ||
    deg < 0 ||
    deg > 360
  ) {
    return null;
  }
  const normalized = ((deg % 360) + 360) % 360;
  const idx = Math.floor((normalized + 11.25) / 22.5) % 16;
  return COMPASS_16[idx];
}

export function formatUtcOffset(offsetSeconds: number | null): string {
  if (offsetSeconds === null || !Number.isFinite(offsetSeconds)) return "Z";
  if (offsetSeconds === 0) return "Z";
  const sign = offsetSeconds >= 0 ? "+" : "-";
  const absSec = Math.abs(Math.trunc(offsetSeconds));
  const hh = String(Math.floor(absSec / 3600)).padStart(2, "0");
  const mm = String(Math.floor((absSec % 3600) / 60)).padStart(2, "0");
  return `${sign}${hh}:${mm}`;
}

export function formatProviderTimestamp(
  rawTime: unknown,
  utcOffsetSeconds: number | null,
): string | null {
  if (typeof rawTime !== "string" || !rawTime.trim()) return null;
  const trimmed = rawTime.trim();
  // Preserve already timezone-explicit ISO strings; otherwise append provider's explicit UTC offset
  const hasOffset = /([zZ]|[+-]\d{2}:\d{2})$/.test(trimmed);
  const candidate = hasOffset
    ? trimmed
    : `${trimmed}:00`.slice(0, 19) + formatUtcOffset(utcOffsetSeconds);
  const parsed = Date.parse(candidate);
  if (Number.isNaN(parsed)) return null;
  return candidate;
}

export class WeatherServiceError extends Error {
  code:
    | "INVALID_COORDINATES"
    | "RATE_LIMITED"
    | "TIMEOUT"
    | "UPSTREAM_HTTP"
    | "MALFORMED_RESPONSE"
    | "NETWORK"
    | "COOLDOWN";
  httpStatus?: number;
  retryAfterSeconds?: number;
  constructor(
    code: WeatherServiceError["code"],
    message: string,
    opts?: { httpStatus?: number; retryAfterSeconds?: number },
  ) {
    super(message);
    this.code = code;
    this.httpStatus = opts?.httpStatus;
    this.retryAfterSeconds = opts?.retryAfterSeconds;
  }
}

function readFiniteNumber(
  obj: Record<string, unknown>,
  key: string,
  missing: string[],
): number | null {
  if (!(key in obj) || obj[key] === null || obj[key] === undefined) {
    missing.push(key);
    return null;
  }
  const val = obj[key];
  if (typeof val !== "number" || !Number.isFinite(val)) {
    missing.push(key);
    return null;
  }
  return val;
}

export function normalizeOpenMeteoResponse(
  raw: unknown,
  fetchedAtMs: number,
): NormalizedWeather {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new WeatherServiceError(
      "MALFORMED_RESPONSE",
      "Weather provider returned a non-object payload.",
    );
  }
  const payload = raw as Record<string, unknown>;
  const current = payload.current;
  if (!current || typeof current !== "object" || Array.isArray(current)) {
    throw new WeatherServiceError(
      "MALFORMED_RESPONSE",
      "Weather provider response missing 'current' object.",
    );
  }
  const curObj = current as Record<string, unknown>;
  const missing: string[] = [];

  const utcOffsetSeconds =
    typeof payload.utc_offset_seconds === "number" &&
    Number.isFinite(payload.utc_offset_seconds)
      ? Math.trunc(payload.utc_offset_seconds)
      : null;
  const timezone =
    typeof payload.timezone === "string" && payload.timezone.trim()
      ? payload.timezone.trim()
      : null;
  const modelTimeIso = formatProviderTimestamp(curObj.time, utcOffsetSeconds);
  if (!modelTimeIso) {
    missing.push("time");
  }

  const temperatureC = readFiniteNumber(curObj, "temperature_2m", missing);
  const apparentTemperatureC = readFiniteNumber(
    curObj,
    "apparent_temperature",
    missing,
  );
  const relativeHumidityPct = readFiniteNumber(
    curObj,
    "relative_humidity_2m",
    missing,
  );
  const precipitationMm = readFiniteNumber(curObj, "precipitation", missing);
  const rainMm = readFiniteNumber(curObj, "rain", missing);
  const cloudCoverPct = readFiniteNumber(curObj, "cloud_cover", missing);
  const windSpeedKmh = readFiniteNumber(curObj, "wind_speed_10m", missing);
  const rawWindDeg = readFiniteNumber(curObj, "wind_direction_10m", missing);
  const compassDirection = degreesToCompass(rawWindDeg);
  if (rawWindDeg !== null && compassDirection === null) {
    missing.push("wind_direction_10m");
  }

  const wmo = mapWmoCode(curObj.weather_code);
  if (wmo.code === null) {
    missing.push("weather_code");
  }

  return {
    providerName: "Open-Meteo",
    providerUrl: OPEN_METEO_HOMEPAGE,
    license: OPEN_METEO_LICENSE,
    status: missing.length > 0 ? "partial" : "ok",
    timezone,
    utcOffsetSeconds,
    modelTimeIso,
    fetchedAtMs,
    temperatureC,
    apparentTemperatureC,
    relativeHumidityPct,
    precipitationMm,
    rainMm,
    cloudCoverPct,
    windSpeedKmh,
    windDirectionDeg: compassDirection !== null ? rawWindDeg : null,
    compassDirection,
    wmoCode: wmo.code,
    conditionLabel: wmo.label,
    iconKey: wmo.iconKey,
    missingFields: missing,
    stale: false,
  };
}

interface CacheEntry {
  weather: NormalizedWeather;
  storedAtMs: number;
}

export interface WeatherServiceOptions {
  cacheTtlMs?: number;
  maxStaleAgeMs?: number;
  refreshCooldownMs?: number;
  timeoutMs?: number;
  maxEntries?: number;
  maxRetries?: number;
  now?: () => number;
  fetcher?: typeof fetch;
}

export class WeatherService {
  private readonly cache = new Map<string, CacheEntry>();
  private readonly inFlight = new Map<
    string,
    { promise: Promise<NormalizedWeather>; signal?: AbortSignal }
  >();
  private readonly blockedUntil = new Map<string, number>();
  private readonly lastRefreshByKey = new Map<string, number>();

  private readonly cacheTtlMs: number;
  private readonly maxStaleAgeMs: number;
  private readonly refreshCooldownMs: number;
  private readonly timeoutMs: number;
  private readonly maxEntries: number;
  private readonly maxRetries: number;
  private readonly now: () => number;
  private readonly fetcher: typeof fetch;

  constructor(options: WeatherServiceOptions = {}) {
    this.cacheTtlMs = options.cacheTtlMs ?? WEATHER_CACHE_TTL_MS;
    this.maxStaleAgeMs = options.maxStaleAgeMs ?? WEATHER_MAX_STALE_AGE_MS;
    this.refreshCooldownMs =
      options.refreshCooldownMs ?? WEATHER_REFRESH_COOLDOWN_MS;
    this.timeoutMs = options.timeoutMs ?? WEATHER_REQUEST_TIMEOUT_MS;
    this.maxEntries = options.maxEntries ?? WEATHER_CACHE_MAX_ENTRIES;
    this.maxRetries = options.maxRetries ?? WEATHER_MAX_RETRIES;
    this.now = options.now ?? (() => Date.now());
    this.fetcher = options.fetcher ?? ((input, init) => fetch(input, init));
  }

  clearCache(): void {
    this.cache.clear();
    this.inFlight.clear();
    this.lastRefreshByKey.clear();
    this.blockedUntil.clear();
  }

  getCacheSize(): number {
    return this.cache.size;
  }

  private setCache(key: string, weather: NormalizedWeather, ts: number): void {
    if (this.cache.has(key)) {
      this.cache.delete(key);
    } else if (this.cache.size >= this.maxEntries) {
      const oldestKey = this.cache.keys().next().value;
      if (oldestKey !== undefined) {
        this.cache.delete(oldestKey);
      }
    }
    this.cache.set(key, { weather, storedAtMs: ts });
  }

  getCachedFresh(
    latitude: number,
    longitude: number,
  ): NormalizedWeather | null {
    const key = makeWeatherCacheKey(latitude, longitude);
    const entry = this.cache.get(key);
    if (!entry) return null;
    const age = this.now() - entry.storedAtMs;
    if (age <= this.cacheTtlMs) {
      // Touch LRU order
      this.cache.delete(key);
      this.cache.set(key, entry);
      return { ...entry.weather, stale: false };
    }
    return null;
  }

  getCachedStale(
    latitude: number,
    longitude: number,
  ): NormalizedWeather | null {
    const key = makeWeatherCacheKey(latitude, longitude);
    const entry = this.cache.get(key);
    if (!entry) return null;
    const age = this.now() - entry.storedAtMs;
    if (age <= this.maxStaleAgeMs) {
      return { ...entry.weather, stale: true };
    }
    this.cache.delete(key);
    return null;
  }

  private buildUrl(lat2: number, lng2: number): string {
    const params = new URLSearchParams({
      latitude: lat2.toFixed(2),
      longitude: lng2.toFixed(2),
      current: WEATHER_VARIABLES.join(","),
      temperature_unit: "celsius",
      wind_speed_unit: "kmh",
      precipitation_unit: "mm",
      timezone: "auto",
      timeformat: "iso8601",
    });
    return `${OPEN_METEO_ENDPOINT}?${params.toString()}`;
  }

  private async fetchOnce(
    url: string,
    outerSignal?: AbortSignal,
  ): Promise<NormalizedWeather> {
    const controller = new AbortController();
    const onOuterAbort = () => controller.abort();
    if (outerSignal) {
      if (outerSignal.aborted) {
        controller.abort();
      } else {
        outerSignal.addEventListener("abort", onOuterAbort, { once: true });
      }
    }
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);

    try {
      const resp = await this.fetcher(url, { signal: controller.signal });
      if (resp.status === 429) {
        const retryHdr = resp.headers?.get?.("Retry-After");
        const parsedRetry = !retryHdr
          ? NaN
          : /^\d+$/.test(retryHdr)
            ? Number(retryHdr)
            : Math.ceil((Date.parse(retryHdr) - this.now()) / 1000);
        throw new WeatherServiceError(
          "RATE_LIMITED",
          "Weather provider rate limit reached.",
          {
            httpStatus: 429,
            retryAfterSeconds: Number.isFinite(parsedRetry)
              ? parsedRetry
              : undefined,
          },
        );
      }
      if (!resp.ok) {
        throw new WeatherServiceError(
          "UPSTREAM_HTTP",
          `Weather provider returned HTTP ${resp.status}.`,
          {
            httpStatus: resp.status,
          },
        );
      }
      let json: unknown;
      try {
        json = await resp.json();
      } catch {
        throw new WeatherServiceError(
          "MALFORMED_RESPONSE",
          "Weather provider returned invalid JSON.",
        );
      }
      return normalizeOpenMeteoResponse(json, this.now());
    } catch (err) {
      if (err instanceof WeatherServiceError) throw err;
      if ((err as Error)?.name === "AbortError") {
        throw new WeatherServiceError(
          outerSignal?.aborted ? "NETWORK" : "TIMEOUT",
          "Weather request timed out or was cancelled.",
        );
      }
      throw new WeatherServiceError(
        "NETWORK",
        `Weather request failed (${(err as Error)?.message || "network error"}).`,
      );
    } finally {
      clearTimeout(timer);
      if (outerSignal) {
        outerSignal.removeEventListener("abort", onOuterAbort);
      }
    }
  }

  async getCurrentWeather(
    latitude: number,
    longitude: number,
    options?: { forceRefresh?: boolean; signal?: AbortSignal },
  ): Promise<NormalizedWeather> {
    if (
      !Number.isFinite(latitude) ||
      !Number.isFinite(longitude) ||
      latitude < -90 ||
      latitude > 90 ||
      longitude < -180 ||
      longitude > 180
    ) {
      throw new WeatherServiceError(
        "INVALID_COORDINATES",
        "Valid latitude and longitude are required.",
      );
    }
    const lat2 = roundCoordinate2(latitude);
    const lng2 = roundCoordinate2(longitude);
    const key = `${lat2.toFixed(2)},${lng2.toFixed(2)}`;

    if (!options?.forceRefresh) {
      const fresh = this.getCachedFresh(lat2, lng2);
      if (fresh) return fresh;
    }
    const wait = (this.blockedUntil.get(key) ?? 0) - this.now();
    if (wait > 0)
      throw new WeatherServiceError(
        "COOLDOWN",
        "Weather rate limit reached. Try again in " +
          Math.ceil(wait / 1000) +
          " seconds.",
      );
    this.blockedUntil.delete(key);
    if (options?.forceRefresh) {
      const last = this.lastRefreshByKey.get(key);
      if (last !== undefined && this.now() - last < this.refreshCooldownMs) {
        throw new WeatherServiceError(
          "COOLDOWN",
          "Please wait briefly before refreshing weather again.",
        );
      }
    }

    const existingFlight = this.inFlight.get(key);
    if (existingFlight && !existingFlight.signal?.aborted) {
      return existingFlight.promise;
    }

    const url = this.buildUrl(lat2, lng2);

    const run = (async (): Promise<NormalizedWeather> => {
      let attempt = 0;
      while (true) {
        try {
          const data = await this.fetchOnce(url, options?.signal);
          if (options?.signal?.aborted)
            throw new WeatherServiceError("NETWORK", "Request cancelled.");
          this.lastRefreshByKey.set(key, this.now());
          this.setCache(key, data, this.now());
          return data;
        } catch (err) {
          const wErr =
            err instanceof WeatherServiceError
              ? err
              : new WeatherServiceError("NETWORK", String(err));
          if (!options?.signal?.aborted && wErr.code === "RATE_LIMITED") {
            this.blockedUntil.set(
              key,
              this.now() +
                Math.max(
                  this.refreshCooldownMs,
                  (wErr.retryAfterSeconds ?? 30) * 1000,
                ),
            );
            this.lastRefreshByKey.set(key, this.now());
          }
          const isClientError =
            wErr.code === "MALFORMED_RESPONSE" ||
            wErr.code === "RATE_LIMITED" ||
            (wErr.httpStatus !== undefined &&
              wErr.httpStatus >= 400 &&
              wErr.httpStatus < 500);
          if (
            attempt < this.maxRetries &&
            !isClientError &&
            !options?.signal?.aborted
          ) {
            attempt += 1;
            continue;
          }
          throw wErr;
        }
      }
    })().finally(() => {
      if (this.inFlight.get(key)?.promise === run) this.inFlight.delete(key);
    });

    this.inFlight.set(key, { promise: run, signal: options?.signal });
    return run;
  }
}
