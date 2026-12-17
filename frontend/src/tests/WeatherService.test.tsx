import { act, renderHook, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { LocationWeatherProvider, useLocationWeather } from "../context/LocationWeatherContext";
import { CURATED_LOCATIONS } from "../lib/locationService";
import {
  WeatherService,
  WeatherServiceError,
  degreesToCompass,
  formatProviderTimestamp,
  mapWmoCode,
  normalizeOpenMeteoResponse,
  roundCoordinate2,
} from "../lib/weatherService";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

function sampleOpenMeteoPayload(overrides: Record<string, unknown> = {}, rootOverrides: Record<string, unknown> = {}) {
  return {
    latitude: 12.97,
    longitude: 77.59,
    utc_offset_seconds: 19800,
    timezone: "Asia/Kolkata",
    current: {
      time: "2026-12-17T21:30",
      temperature_2m: 23.4,
      relative_humidity_2m: 62,
      apparent_temperature: 24.1,
      precipitation: 0,
      rain: 0,
      weather_code: 2,
      cloud_cover: 35,
      wind_speed_10m: 11.2,
      wind_direction_10m: 90,
      ...overrides,
    },
    ...rootOverrides,
  };
}

it("rounds coordinates to 2 decimals, requests exact Open-Meteo params, normalizes zero vs null, WMO codes, compass & timezone", async () => {
  expect(roundCoordinate2(12.974999)).toBe(12.97);
  expect(roundCoordinate2(-0.001)).toBe(0);

  expect(degreesToCompass(0)).toBe("N");
  expect(degreesToCompass(360)).toBe("N");
  expect(degreesToCompass(90)).toBe("E");
  expect(degreesToCompass(180)).toBe("S");
  expect(degreesToCompass(270)).toBe("W");
  expect(degreesToCompass(-1)).toBeNull();
  expect(degreesToCompass(361)).toBeNull();
  expect(degreesToCompass(NaN)).toBeNull();

  expect(mapWmoCode(95)).toEqual({ code: 95, label: "Thunderstorm", iconKey: "thunderstorm" });
  expect(mapWmoCode(999)).toEqual({ code: null, label: "Conditions unavailable", iconKey: "unknown" });
  expect(mapWmoCode("3")).toEqual({ code: null, label: "Conditions unavailable", iconKey: "unknown" });

  expect(formatProviderTimestamp("2026-12-17T21:30", 19800)).toBe("2026-12-17T21:30:00+05:30");

  const fetcher = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => sampleOpenMeteoPayload(),
  } as unknown as Response);

  const svc = new WeatherService({ fetcher, now: () => 1_000_000 });
  const w = await svc.getCurrentWeather(12.97499, 77.59499);

  expect(fetcher).toHaveBeenCalledTimes(1);
  const calledUrl = String(fetcher.mock.calls[0][0]);
  expect(calledUrl).toContain("latitude=12.97");
  expect(calledUrl).toContain("longitude=77.59");
  expect(calledUrl).toContain("temperature_unit=celsius");
  expect(calledUrl).toContain("wind_speed_unit=kmh");
  expect(calledUrl).toContain("precipitation_unit=mm");
  expect(calledUrl).toContain("timezone=auto");
  expect(calledUrl).toContain("timeformat=iso8601");

  // Zero precipitation must stay 0 (not null/missing)
  expect(w.status).toBe("ok");
  expect(w.precipitationMm).toBe(0);
  expect(w.rainMm).toBe(0);
  expect(w.compassDirection).toBe("E");
  expect(w.conditionLabel).toBe("Partly cloudy");
  expect(w.modelTimeIso).toBe("2026-12-17T21:30:00+05:30");
  expect(w.missingFields).toEqual([]);

  // Partial weather: missing apparent_temperature remains null (never converted to 0)
  const partial = normalizeOpenMeteoResponse(sampleOpenMeteoPayload({ apparent_temperature: null, weather_code: 999 }), 100);
  expect(partial.status).toBe("partial");
  expect(partial.apparentTemperatureC).toBeNull();
  expect(partial.conditionLabel).toBe("Conditions unavailable");
  expect(partial.missingFields).toContain("apparent_temperature");
  expect(partial.missingFields).toContain("weather_code");
});

it("handles cache hits, TTL expiry, LRU capacity eviction, in-flight dedup, cooldown, retries, 429 & malformed payloads", async () => {
  let clock = 10_000;
  const fetcher = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => sampleOpenMeteoPayload(),
  } as unknown as Response);

  const svc = new WeatherService({
    fetcher,
    cacheTtlMs: 1000,
    maxStaleAgeMs: 5000,
    refreshCooldownMs: 500,
    maxEntries: 2,
    maxRetries: 1,
    now: () => clock,
  });

  // In-flight dedup: two concurrent calls share 1 fetch
  const [a, b] = await Promise.all([svc.getCurrentWeather(12.971, 77.591), svc.getCurrentWeather(12.972, 77.592)]);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(a.temperatureC).toBe(23.4);
  expect(b.temperatureC).toBe(23.4);

  // Cache hit within TTL
  clock += 400;
  await svc.getCurrentWeather(12.971, 77.591);
  expect(fetcher).toHaveBeenCalledTimes(1);

  // Manual forceRefresh within cooldown rejected
  await expect(svc.getCurrentWeather(12.971, 77.591, { forceRefresh: true })).rejects.toMatchObject({ code: "COOLDOWN" });

  // LRU capacity max=2 evicts oldest when 3rd distinct location inserted
  clock += 1000;
  await svc.getCurrentWeather(51.5, -0.1);
  await svc.getCurrentWeather(40.7, -74.0);
  expect(svc.getCacheSize()).toBe(2);
  expect(svc.getCachedFresh(12.971, 77.591)).toBeNull();

  // Retry once on 500 -> succeeds on 2nd attempt
  fetcher.mockReset();
  fetcher
    .mockResolvedValueOnce({ ok: false, status: 500, json: async () => ({}) } as unknown as Response)
    .mockResolvedValueOnce({ ok: true, status: 200, json: async () => sampleOpenMeteoPayload({ temperature_2m: 25 }) } as unknown as Response);
  clock += 1000;
  const retried = await svc.getCurrentWeather(35.6, 139.7);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(retried.temperatureC).toBe(25);

  // No retry on 400 / 429 / malformed JSON
  fetcher.mockReset();
  fetcher.mockResolvedValueOnce({
    ok: false,
    status: 429,
    headers: new Headers({ "Retry-After": "45" }),
  } as unknown as Response);
  await expect(svc.getCurrentWeather(10.0, 20.0)).rejects.toMatchObject({
    code: "RATE_LIMITED",
    httpStatus: 429,
    retryAfterSeconds: 45,
  });
  expect(fetcher).toHaveBeenCalledTimes(1);

  fetcher.mockReset();
  fetcher.mockResolvedValueOnce({
    ok: true,
    status: 200,
    json: async () => {
      throw new SyntaxError("bad json");
    },
  } as unknown as Response);
  await expect(svc.getCurrentWeather(11.0, 21.0)).rejects.toThrow(WeatherServiceError);
  expect(fetcher).toHaveBeenCalledTimes(1);

  // Stale expiry beyond maxStaleAgeMs (5000ms) returns null
  clock += 6000;
  expect(svc.getCachedStale(35.6, 139.7)).toBeNull();
});

it("protects against rapid location switching races, same-location stale fallback, clearLocation, and logout cleanup", async () => {
  let resolveA!: (v: Response) => void;
  let resolveB!: (v: Response) => void;
  let callIdx = 0;

  const fetcher = vi.fn().mockImplementation(() => {
    callIdx += 1;
    if (callIdx === 1) {
      return new Promise<Response>((res) => {
        resolveA = res;
      });
    }
    return new Promise<Response>((res) => {
      resolveB = res;
    });
  });

  const svc = new WeatherService({ fetcher, cacheTtlMs: 0, maxStaleAgeMs: 60_000, refreshCooldownMs: 0, maxRetries: 0 });
  let tok: string | null = "tok-1";
  const Wrapper = ({ children }: { children: React.ReactNode }) => (
    <LocationWeatherProvider token={tok} weatherService={svc}>
      {children}
    </LocationWeatherProvider>
  );

  const { result, rerender } = renderHook(() => useLocationWeather(), { wrapper: Wrapper });

  // Select Location A (Bengaluru) -> in flight
  act(() => {
    result.current.selectCuratedLocation(CURATED_LOCATIONS[0], true);
  });
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));

  // Switch rapidly to Location B (London) -> completes first with 11C
  act(() => {
    result.current.selectCuratedLocation(CURATED_LOCATIONS[3], true);
  });
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));

  await act(async () => {
    resolveB({ ok: true, status: 200, json: async () => sampleOpenMeteoPayload({ temperature_2m: 11.0 }, { timezone: "Europe/London" }) } as unknown as Response);
  });
  await waitFor(() => expect(result.current.weatherStatus).toBe("ready"));
  expect(result.current.weather?.temperatureC).toBe(11.0);

  // Delayed A response (28C) resolves late -> MUST NOT overwrite B's weather!
  await act(async () => {
    resolveA({ ok: true, status: 200, json: async () => sampleOpenMeteoPayload({ temperature_2m: 28.0 }, { timezone: "Asia/Kolkata" }) } as unknown as Response);
  });
  expect(result.current.weather?.temperatureC).toBe(11.0);
  expect(result.current.weather?.timezone).toBe("Europe/London");

  // Same-location failure serves cached London weather as stale (never Bengaluru)
  fetcher.mockRejectedValueOnce(new Error("offline"));
  await act(async () => {
    await result.current.refreshWeather({ force: true });
  });
  expect(result.current.weatherStatus).toBe("stale");
  expect(result.current.weather?.stale).toBe(true);
  expect(result.current.weather?.temperatureC).toBe(11.0);

  // Clear location wipes state & cache cleanly
  act(() => {
    result.current.clearLocation();
  });
  expect(result.current.weather).toBeNull();
  expect(result.current.weatherStatus).toBe("idle");
  expect(svc.getCacheSize()).toBe(0);

  // Logout wipes state cleanly
  act(() => {
    result.current.selectCuratedLocation(CURATED_LOCATIONS[0], true);
  });
  tok = null;
  rerender();
  expect(result.current.weather).toBeNull();
  expect(result.current.location.status).toBe("idle");
});

it("allows immediate retry after network outage without cooldown blocking recovery, while keeping 429 cooldown", async () => {
  const clock = 1_000_000;
  const fetcher = vi
    .fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => sampleOpenMeteoPayload({ temperature_2m: 23.9 }),
    } as unknown as Response)
    .mockResolvedValueOnce({
      ok: false,
      status: 429,
      headers: new Headers({ "Retry-After": "60" }),
    } as unknown as Response);

  const svc = new WeatherService({ fetcher, refreshCooldownMs: 30_000, maxRetries: 0, now: () => clock });
  await expect(svc.getCurrentWeather(19.08, 72.88)).rejects.toThrow(/failed/i);

  // Immediate forced Retry succeeds without hitting cooldown
  const recovered = await svc.getCurrentWeather(19.08, 72.88, { forceRefresh: true });
  expect(recovered.temperatureC).toBe(23.9);

  // Immediate second forced refresh within 30s IS throttled by cooldown
  await expect(svc.getCurrentWeather(19.08, 72.88, { forceRefresh: true })).rejects.toMatchObject({ code: "COOLDOWN" });

  // Different coordinate returning HTTP 429 starts cooldown immediately
  await expect(svc.getCurrentWeather(51.51, -0.13, { forceRefresh: true })).rejects.toMatchObject({ code: "RATE_LIMITED" });
  await expect(svc.getCurrentWeather(51.51, -0.13, { forceRefresh: true })).rejects.toMatchObject({ code: "COOLDOWN" });
});
