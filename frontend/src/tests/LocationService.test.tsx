import { act, renderHook, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LocationWeatherProvider, useLocationWeather } from "../context/LocationWeatherContext";
import { ApiError, api } from "../lib/api";
import { CURATED_LOCATIONS, validateCoordinates } from "../lib/locationService";

function makeWrapper(token: string | null = "tok-1", cooldownMs = 0) {
  return ({ children }: { children: React.ReactNode }) => (
    <LocationWeatherProvider token={token} cooldownMs={cooldownMs}>
      {children}
    </LocationWeatherProvider>
  );
}

const origGeo = navigator.geolocation;
const origPerm = navigator.permissions;
const origSecure = window.isSecureContext;

beforeEach(() => {
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  Object.defineProperty(navigator, "permissions", {
    configurable: true,
    value: { query: vi.fn().mockResolvedValue({ state: "prompt" }) },
  });
});

afterEach(() => {
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: origGeo });
  Object.defineProperty(navigator, "permissions", { configurable: true, value: origPerm });
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: origSecure });
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

it("does not prompt automatically on mount and enforces explicit grant + reverse geocode without persisting coordinates", async () => {
  const getCurrentPosition = vi.fn((success: PositionCallback) => {
    success({
      coords: {
        latitude: 12.971612,
        longitude: 77.594612,
        accuracy: 45,
        altitude: null,
        altitudeAccuracy: null,
        heading: null,
        speed: null,
        toJSON: () => ({}),
      },
      timestamp: 1700000000000,
      toJSON: () => ({}),
    });
  });
  const watchPosition = vi.fn();
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition, watchPosition },
  });
  const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
  const revSpy = vi.spyOn(api, "reverseGeocode").mockResolvedValue({
    status: "ok",
    locality: "Bengaluru",
    city: "Bengaluru",
    region: "Karnataka",
    country: "India",
    country_code: "IN",
    place_label: "Bengaluru, Karnataka, IN",
    provider: "google_geocoding",
  });

  const { result } = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  expect(result.current.location.status).toBe("idle");
  expect(getCurrentPosition).not.toHaveBeenCalled();

  await act(async () => {
    await result.current.requestLocation();
  });

  expect(watchPosition).not.toHaveBeenCalled();
  expect(revSpy).toHaveBeenCalledWith("tok-1", { latitude: 12.971612, longitude: 77.594612 });
  await waitFor(() => expect(result.current.location.geocodingStatus).toBe("success"));
  expect(result.current.location.status).toBe("granted");
  expect(result.current.location.approximate).toBe(false);
  expect(result.current.location.placeLabel).toBe("Bengaluru, Karnataka, IN");

  // Privacy checks: no local/session storage, cookies, or coordinate logging
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
  expect(document.cookie).toBe("");
  expect(JSON.stringify(logSpy.mock.calls)).not.toContain("12.971612");
});

it("marks approximate when accuracy > 1000m and preserves coordinates when reverse geocoding fails/unconfigured", async () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (ok: PositionCallback) =>
        ok({
          coords: { latitude: 19.076, longitude: 72.8777, accuracy: 2500, altitude: null, altitudeAccuracy: null, heading: null, speed: null, toJSON: () => ({}) },
          timestamp: Date.now(),
          toJSON: () => ({}),
        }),
    },
  });
  vi.spyOn(api, "reverseGeocode").mockRejectedValue(new ApiError(503, "not configured"));

  const { result } = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await result.current.requestLocation();
  });

  await waitFor(() => expect(result.current.location.geocodingStatus).toBe("unconfigured"));
  expect(result.current.location.status).toBe("granted");
  expect(result.current.location.latitude).toBe(19.076);
  expect(result.current.location.longitude).toBe(72.8777);
  expect(result.current.location.approximate).toBe(true);
});

it("handles permission denied, permissions unsupported, geolocation unsupported, insecure context, timeout, unavailable, and invalid coordinates", async () => {
  // 1. Permission API denied
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition: vi.fn() } });
  Object.defineProperty(navigator, "permissions", {
    configurable: true,
    value: { query: vi.fn().mockResolvedValue({ state: "denied" }) },
  });
  const deniedHook = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await deniedHook.result.current.requestLocation();
  });
  expect(deniedHook.result.current.location.status).toBe("denied");

  // 2. Permissions API unsupported still calls geolocation cleanly
  Object.defineProperty(navigator, "permissions", { configurable: true, value: undefined });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (_ok: PositionCallback, err?: PositionErrorCallback | null) =>
        err?.({ code: 3, message: "timeout", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }),
    },
  });
  const toHook = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await toHook.result.current.requestLocation();
  });
  expect(toHook.result.current.location.status).toBe("timeout");

  // 3. Position unavailable & invalid coordinates
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (ok: PositionCallback) =>
        ok({
          coords: { latitude: 150, longitude: 20, accuracy: 10, altitude: null, altitudeAccuracy: null, heading: null, speed: null, toJSON: () => ({}) },
          timestamp: Date.now(),
          toJSON: () => ({}),
        }),
    },
  });
  const badCoordHook = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await badCoordHook.result.current.requestLocation();
  });
  expect(badCoordHook.result.current.location.status).toBe("unavailable");
  expect(badCoordHook.result.current.location.errorCode).toBe("INVALID_COORDINATES");

  // 4. Geolocation unsupported & Insecure context
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: undefined });
  const unsupHook = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await unsupHook.result.current.requestLocation();
  });
  expect(unsupHook.result.current.location.status).toBe("unsupported");

  Object.defineProperty(window, "isSecureContext", { configurable: true, value: false });
  const insecHook = renderHook(() => useLocationWeather(), { wrapper: makeWrapper() });
  await act(async () => {
    await insecHook.result.current.requestLocation();
  });
  expect(insecHook.result.current.location.status).toBe("insecure_context");
});

it("enforces duplicate-click lock, refresh cooldown, stale-callback protection, manual fallback, clearLocation, and logout reset", async () => {
  let pendingSuccess: PositionCallback | null = null;
  const getCurrentPosition = vi.fn((ok: PositionCallback) => {
    pendingSuccess = ok;
  });
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition } });

  // Cooldown 30s test + duplicate request prevention
  const { result } = renderHook(
    () => useLocationWeather(),
    {
      wrapper: ({ children }) => (
        <LocationWeatherProvider token="tok-a" cooldownMs={30_000}>
          {children}
        </LocationWeatherProvider>
      ),
    }
  );

  let req1!: Promise<void>;
  act(() => {
    req1 = result.current.requestLocation();
  });
  await waitFor(() => expect(result.current.location.status).toBe("requesting"));
  // Duplicate concurrent click must not trigger second geolocation call
  await act(async () => {
    await result.current.requestLocation();
  });
  expect(getCurrentPosition).toHaveBeenCalledTimes(1);

  // Clear location while geolocation is in-flight; delayed callback must NOT restore coordinates
  act(() => {
    result.current.clearLocation();
  });
  expect(result.current.location.status).toBe("cleared");
  await act(async () => {
    pendingSuccess?.({
      coords: { latitude: 10, longitude: 20, accuracy: 10, altitude: null, altitudeAccuracy: null, heading: null, speed: null, toJSON: () => ({}) },
      timestamp: Date.now(),
      toJSON: () => ({}),
    });
    await req1;
  });
  expect(result.current.location.status).toBe("cleared");
  expect(result.current.location.latitude).toBeNull();

  // Cooldown check after recent attempt (note clearLocation resets lastGpsAttemptRef so trigger one GPS then repeat)
  pendingSuccess = null;
  let req2!: Promise<void>;
  act(() => {
    req2 = result.current.requestLocation();
  });
  await waitFor(() => expect(pendingSuccess).not.toBeNull());
  vi.spyOn(api, "reverseGeocode").mockResolvedValue({
    status: "zero_results",
    locality: null,
    city: null,
    region: null,
    country: null,
    country_code: null,
    place_label: null,
    provider: "google_geocoding",
  });
  await act(async () => {
    pendingSuccess?.({
      coords: { latitude: 51.5, longitude: -0.1, accuracy: 20, altitude: null, altitudeAccuracy: null, heading: null, speed: null, toJSON: () => ({}) },
      timestamp: Date.now(),
      toJSON: () => ({}),
    });
    await req2;
  });
  await act(async () => {
    await result.current.requestLocation();
  });
  expect(result.current.location.errorCode).toBe("COOLDOWN_ACTIVE");

  // Manual curated location + Manual label-only (no coordinates, no weatherAuthorized)
  act(() => {
    result.current.selectCuratedLocation(CURATED_LOCATIONS[0], true);
  });
  expect(result.current.location.status).toBe("manual");
  expect(result.current.location.source).toBe("manual");
  expect(result.current.location.weatherAuthorized).toBe(true);

  act(() => {
    result.current.setManualLabelOnly("Custom Town");
  });
  expect(result.current.location.placeLabel).toBe("Custom Town");
  expect(result.current.location.latitude).toBeNull();
  expect(result.current.location.weatherAuthorized).toBe(false);

  expect(validateCoordinates(NaN, 10)).toBeNull();
  expect(validateCoordinates(95, 10)).toBeNull();

  await act(async () => {
    await result.current.selectManualCoordinates(200, 10);
  });
  expect(result.current.location.errorCode).toBe("INVALID_COORDINATES");

  await act(async () => {
    await result.current.selectManualCoordinates(51.5074, -0.1278, { label: "London, GB", authorizeWeather: true });
  });
  expect(result.current.location.status).toBe("manual");
  expect(result.current.location.latitude).toBe(51.5074);
});

it("clears location and weather state when token changes or logs out", () => {
  let activeToken: string | null = "tok-1";
  const Wrapper = ({ children }: { children: React.ReactNode }) => (
    <LocationWeatherProvider token={activeToken}>{children}</LocationWeatherProvider>
  );
  const { result, rerender } = renderHook(() => useLocationWeather(), { wrapper: Wrapper });

  act(() => {
    result.current.selectCuratedLocation(CURATED_LOCATIONS[0], true);
  });
  expect(result.current.location.city).toBe("Bengaluru");

  activeToken = null;
  rerender();
  expect(result.current.location.status).toBe("idle");
  expect(result.current.location.latitude).toBeNull();
  expect(result.current.location.weatherAuthorized).toBe(false);
});
