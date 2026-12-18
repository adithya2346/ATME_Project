import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { ApiError, api } from "../lib/api";
import {
  GEOLOCATION_REFRESH_COOLDOWN_MS,
  isGeolocationSupported,
  isSecureGeolocationContext,
  queryGeolocationPermission,
  requestBrowserCurrentPosition,
  validateCoordinates,
} from "../lib/locationService";
import {
  applyGeolocationFailure,
  buildCuratedLocationState,
  createInitialLocationState,
} from "../lib/locationWeatherHelpers";
import type { WeatherService } from "../lib/weatherService";
import type {
  CuratedLocation,
  LocationState,
  NormalizedWeather,
  WeatherStatus,
} from "../types/locationWeather";

export const WEATHER_REFRESH_MS = 15 * 60_000;

let weatherServiceModulePromise: Promise<
  typeof import("../lib/weatherService")
> | null = null;
function loadWeatherServiceModule(): Promise<
  typeof import("../lib/weatherService")
> {
  if (!weatherServiceModulePromise) {
    weatherServiceModulePromise = import("../lib/weatherService");
  }
  return weatherServiceModulePromise;
}

export interface LocationWeatherContextValue {
  location: LocationState;
  weather: NormalizedWeather | null;
  weatherStatus: WeatherStatus;
  weatherError: string | null;
  setWeather: React.Dispatch<React.SetStateAction<NormalizedWeather | null>>;
  requestLocation: (options?: {
    authorizeWeather?: boolean;
    force?: boolean;
  }) => Promise<void>;
  refreshWeather: (options?: { force?: boolean }) => Promise<void>;
  selectCuratedLocation: (
    preset: CuratedLocation,
    authorizeWeather?: boolean,
  ) => void;
  selectManualCoordinates: (
    latitude: number,
    longitude: number,
    options?: { label?: string; authorizeWeather?: boolean },
  ) => Promise<void>;
  setManualLabelOnly: (label: string) => void;
  clearLocation: () => void;
}

const LocationWeatherContext = createContext<
  LocationWeatherContextValue | undefined
>(undefined);

export function LocationWeatherProvider({
  token,
  cooldownMs = GEOLOCATION_REFRESH_COOLDOWN_MS,
  weatherService: injectedWeatherService,
  children,
}: {
  token: string | null;
  cooldownMs?: number;
  weatherService?: WeatherService;
  children: React.ReactNode;
}) {
  const [location, setLocation] = useState<LocationState>(() =>
    createInitialLocationState(0),
  );
  const [weather, setWeather] = useState<NormalizedWeather | null>(null);
  const [weatherStatus, setWeatherStatus] = useState<WeatherStatus>("idle");
  const [weatherError, setWeatherError] = useState<string | null>(null);

  const defaultServiceRef = useRef<WeatherService | null>(null);
  const getWeatherService = useCallback(async (): Promise<WeatherService> => {
    if (injectedWeatherService) return injectedWeatherService;
    if (!defaultServiceRef.current) {
      const mod = await loadWeatherServiceModule();
      if (!defaultServiceRef.current)
        defaultServiceRef.current = new mod.WeatherService();
    }
    return defaultServiceRef.current;
  }, [injectedWeatherService]);

  const clearCachedWeather = useCallback(() => {
    injectedWeatherService?.clearCache();
    defaultServiceRef.current?.clearCache();
  }, [injectedWeatherService]);

  const revisionRef = useRef(0);
  const inFlightRef = useRef(false);
  const lastGpsAttemptRef = useRef<number | null>(null);
  const mountedRef = useRef(true);
  const weatherAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      revisionRef.current += 1;
      inFlightRef.current = false;
      weatherAbortRef.current?.abort();
    };
  }, []);

  const clearLocation = useCallback(() => {
    revisionRef.current += 1;
    inFlightRef.current = false;
    lastGpsAttemptRef.current = null;
    weatherAbortRef.current?.abort();
    clearCachedWeather();
    if (!mountedRef.current) return;
    setWeather(null);
    setWeatherStatus("idle");
    setWeatherError(null);
    setLocation({
      ...createInitialLocationState(revisionRef.current),
      status: "cleared",
    });
  }, [clearCachedWeather]);

  const prevTokenRef = useRef<string | null>(token);
  useEffect(() => {
    if (prevTokenRef.current !== token) {
      prevTokenRef.current = token;
      revisionRef.current += 1;
      inFlightRef.current = false;
      lastGpsAttemptRef.current = null;
      weatherAbortRef.current?.abort();
      clearCachedWeather();
      setWeather(null);
      setWeatherStatus("idle");
      setWeatherError(null);
      setLocation(createInitialLocationState(revisionRef.current));
    }
  }, [token, clearCachedWeather]);

  const fetchWeatherForLocation = useCallback(
    async (rev: number, lat: number, lng: number, forceRefresh: boolean) => {
      weatherAbortRef.current?.abort();
      const ac = new AbortController();
      weatherAbortRef.current = ac;
      setWeatherStatus("loading");
      setWeatherError(null);

      let svc: WeatherService;
      try {
        svc = await getWeatherService();
      } catch (err) {
        if (
          !mountedRef.current ||
          revisionRef.current !== rev ||
          ac.signal.aborted
        )
          return;
        setWeather(null);
        setWeatherStatus("unavailable");
        setWeatherError(
          (err as Error)?.message || "Weather module unavailable.",
        );
        return;
      }

      if (
        !mountedRef.current ||
        revisionRef.current !== rev ||
        ac.signal.aborted
      )
        return;
      try {
        const res = await svc.getCurrentWeather(lat, lng, {
          forceRefresh,
          signal: ac.signal,
        });
        if (
          !mountedRef.current ||
          revisionRef.current !== rev ||
          ac.signal.aborted
        )
          return;
        setWeather(res);
        setWeatherStatus(res.stale ? "stale" : "ready");
        setWeatherError(null);
      } catch (err) {
        if (
          !mountedRef.current ||
          revisionRef.current !== rev ||
          ac.signal.aborted
        )
          return;
        const fresh = svc.getCachedFresh(lat, lng);
        if (fresh) {
          setWeather(fresh);
          setWeatherStatus("ready");
          setWeatherError(
            (err as Error).message ||
              "Unable to refresh weather; showing cached data.",
          );
          return;
        }
        const stale = svc.getCachedStale(lat, lng);
        if (stale) {
          setWeather(stale);
          setWeatherStatus("stale");
          setWeatherError(
            (err as Error).message ||
              "Unable to refresh weather; showing cached data.",
          );
        } else {
          setWeather(null);
          setWeatherStatus("unavailable");
          setWeatherError(
            (err as Error).message || "Weather is unavailable right now.",
          );
        }
      }
    },
    [getWeatherService],
  );

  // Refresh weather for the chosen position only. Never re-prompt for GPS on a timer.
  useEffect(() => {
    const latitude = location.latitude,
      longitude = location.longitude,
      revision = location.revision;
    const status = location.status,
      weatherAuthorized = location.weatherAuthorized;
    if (
      !weatherAuthorized ||
      latitude === null ||
      longitude === null ||
      !["granted", "manual"].includes(status)
    )
      return;
    let requestedAt: number | null = null;
    let timer: number | undefined;
    const update = () => {
      window.clearTimeout(timer);
      if (document.hidden || revisionRef.current !== revision) return;
      if (!navigator.onLine) {
        weatherAbortRef.current?.abort();
        const service = injectedWeatherService ?? defaultServiceRef.current;
        const cached = service?.getCachedStale(latitude, longitude) ?? null;
        setWeather(cached);
        setWeatherStatus(cached ? "stale" : "unavailable");
        if (cached) timer = window.setTimeout(update, WEATHER_REFRESH_MS);
        setWeatherError("Offline. Weather will refresh when you reconnect.");
        requestedAt = null;
        return;
      }
      const wait =
        requestedAt === null
          ? 0
          : WEATHER_REFRESH_MS - (Date.now() - requestedAt);
      if (wait <= 0) {
        requestedAt = Date.now();
        void fetchWeatherForLocation(revision, latitude, longitude, false);
      }
      timer = window.setTimeout(update, wait > 0 ? wait : WEATHER_REFRESH_MS);
    };
    update();

    document.addEventListener("visibilitychange", update);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, [
    location.revision,
    location.status,
    location.latitude,
    location.longitude,
    location.weatherAuthorized,
    injectedWeatherService,
    fetchWeatherForLocation,
  ]);

  const refreshWeather = useCallback(
    async (options?: { force?: boolean }) => {
      if (
        location.latitude === null ||
        location.longitude === null ||
        !location.weatherAuthorized
      )
        return;
      await fetchWeatherForLocation(
        location.revision,
        location.latitude,
        location.longitude,
        options?.force ?? true,
      );
    },
    [
      fetchWeatherForLocation,
      location.latitude,
      location.longitude,
      location.revision,
      location.weatherAuthorized,
    ],
  );

  const runReverseGeocode = useCallback(
    async (rev: number, lat: number, lng: number) => {
      if (!token) {
        if (mountedRef.current && revisionRef.current === rev) {
          setLocation((prev) =>
            prev.revision === rev
              ? { ...prev, geocodingStatus: "failed" }
              : prev,
          );
        }
        return;
      }
      try {
        const res = await api.reverseGeocode(token, {
          latitude: lat,
          longitude: lng,
        });
        if (!mountedRef.current || revisionRef.current !== rev) return;
        setLocation((prev) =>
          prev.revision === rev
            ? {
                ...prev,
                city: res.city,
                region: res.region,
                country: res.country,
                countryCode: res.country_code,
                placeLabel: res.place_label || prev.placeLabel,
                geocodingStatus: res.status === "ok" ? "success" : "failed",
              }
            : prev,
        );
      } catch (err) {
        if (!mountedRef.current || revisionRef.current !== rev) return;
        const isUnconfigured = err instanceof ApiError && err.status === 503;
        setLocation((prev) =>
          prev.revision === rev
            ? {
                ...prev,
                geocodingStatus: isUnconfigured ? "unconfigured" : "failed",
              }
            : prev,
        );
      }
    },
    [token],
  );

  const requestLocation = useCallback(
    async (options?: { authorizeWeather?: boolean; force?: boolean }) => {
      if (inFlightRef.current) return;
      const now = Date.now();
      if (
        !options?.force &&
        lastGpsAttemptRef.current !== null &&
        now - lastGpsAttemptRef.current < cooldownMs
      ) {
        setLocation((prev) => ({
          ...prev,
          errorCode: "COOLDOWN_ACTIVE",
          errorMessage:
            "Please wait a few seconds before refreshing location again.",
        }));
        return;
      }
      if (!isSecureGeolocationContext()) {
        setLocation((prev) => ({
          ...prev,
          status: "insecure_context",
          errorCode: "INSECURE_CONTEXT",
          errorMessage:
            "Browser location requires HTTPS (or localhost). Select a location manually instead.",
        }));
        return;
      }
      if (!isGeolocationSupported()) {
        setLocation((prev) => ({
          ...prev,
          status: "unsupported",
          permissionState: "unsupported",
          errorCode: "UNSUPPORTED",
          errorMessage:
            "Geolocation is not supported in this browser. Choose a location manually.",
        }));
        return;
      }

      const entryRev = revisionRef.current;
      const perm = await queryGeolocationPermission();
      if (!mountedRef.current || revisionRef.current !== entryRev) return;
      if (perm === "denied") {
        setLocation((prev) => ({
          ...prev,
          status: "denied",
          permissionState: "denied",
          weatherAuthorized: false,
          errorCode: "PERMISSION_DENIED",
          errorMessage:
            "Location access is disabled in browser settings. Enable permission or select a location manually.",
        }));
        return;
      }

      inFlightRef.current = true;
      lastGpsAttemptRef.current = now;
      const rev = ++revisionRef.current;
      weatherAbortRef.current?.abort();
      setWeather(null);
      setWeatherError(null);
      setWeatherStatus("idle");
      const authorizeWeather = options?.authorizeWeather ?? true;
      setLocation((prev) => ({
        ...prev,
        status: "requesting",
        permissionState: perm,
        errorCode: null,
        errorMessage: null,
        revision: rev,
      }));

      try {
        const pos = await requestBrowserCurrentPosition();
        if (!mountedRef.current || revisionRef.current !== rev) return;
        inFlightRef.current = false;
        setLocation((prev) => ({
          ...prev,
          status: "granted",
          source: "gps",
          latitude: pos.latitude,
          longitude: pos.longitude,
          accuracyMeters: pos.accuracyMeters,
          positionTimestampMs: pos.timestampMs,
          approximate: pos.approximate,
          permissionState: "granted",
          geocodingStatus: "pending",
          placeLabel: null,
          city: null,
          region: null,
          country: null,
          countryCode: null,
          errorCode: null,
          errorMessage: null,
          revision: rev,
          weatherAuthorized: authorizeWeather,
        }));
        void runReverseGeocode(rev, pos.latitude, pos.longitude);
      } catch (err) {
        if (!mountedRef.current || revisionRef.current !== rev) return;
        inFlightRef.current = false;
        setLocation((prev) => applyGeolocationFailure(prev, err, rev));
      }
    },
    [cooldownMs, runReverseGeocode],
  );

  const selectCuratedLocation = useCallback(
    (preset: CuratedLocation, authorizeWeather = true) => {
      const valid = validateCoordinates(preset.latitude, preset.longitude);
      if (!valid) return;
      inFlightRef.current = false;
      const rev = ++revisionRef.current;
      weatherAbortRef.current?.abort();
      setWeatherStatus("idle");
      setWeatherError(null);
      setWeather(null);
      setLocation(
        buildCuratedLocationState(
          preset,
          valid.latitude,
          valid.longitude,
          rev,
          authorizeWeather,
        ),
      );
    },
    [],
  );

  const selectManualCoordinates = useCallback(
    async (
      latitude: number,
      longitude: number,
      options?: { label?: string; authorizeWeather?: boolean },
    ) => {
      const valid = validateCoordinates(latitude, longitude);
      if (!valid) {
        setLocation((prev) => ({
          ...prev,
          errorCode: "INVALID_COORDINATES",
          errorMessage:
            "Enter finite coordinates: latitude [-90, 90], longitude [-180, 180].",
        }));
        return;
      }
      inFlightRef.current = false;
      const rev = ++revisionRef.current;
      weatherAbortRef.current?.abort();
      setWeatherStatus("idle");
      setWeatherError(null);
      setWeather(null);
      setLocation({
        ...createInitialLocationState(rev),
        status: "manual",
        source: "manual",
        latitude: valid.latitude,
        longitude: valid.longitude,
        positionTimestampMs: Date.now(),
        placeLabel: options?.label?.trim() || null,
        geocodingStatus: token ? "pending" : "idle",
        revision: rev,
        weatherAuthorized: options?.authorizeWeather ?? true,
      });
      if (token) await runReverseGeocode(rev, valid.latitude, valid.longitude);
    },
    [runReverseGeocode, token],
  );

  const setManualLabelOnly = useCallback((label: string) => {
    const cleaned = label.trim();
    if (!cleaned) return;
    inFlightRef.current = false;
    const rev = ++revisionRef.current;
    weatherAbortRef.current?.abort();
    setWeatherStatus("idle");
    setWeatherError(null);
    setWeather(null);
    setLocation({
      ...createInitialLocationState(rev),
      status: "manual",
      source: "manual",
      placeLabel: cleaned,
      geocodingStatus: "idle",
      positionTimestampMs: Date.now(),
      revision: rev,
      weatherAuthorized: false,
    });
  }, []);

  return (
    <LocationWeatherContext.Provider
      value={{
        location,
        weather,
        weatherStatus,
        weatherError,
        setWeather,
        requestLocation,
        refreshWeather,
        selectCuratedLocation,
        selectManualCoordinates,
        setManualLabelOnly,
        clearLocation,
      }}
    >
      {children}
    </LocationWeatherContext.Provider>
  );
}

export function useLocationWeather(): LocationWeatherContextValue {
  const ctx = useContext(LocationWeatherContext);
  if (!ctx)
    throw new Error(
      "useLocationWeather must be used within LocationWeatherProvider",
    );
  return ctx;
}
