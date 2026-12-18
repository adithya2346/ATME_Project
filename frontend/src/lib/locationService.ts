import type { CuratedLocation, PermissionStateValue } from "../types/locationWeather";

export const APPROXIMATE_ACCURACY_THRESHOLD_METERS = 1000;
export const GEOLOCATION_REFRESH_COOLDOWN_MS = 30_000;

export const DEFAULT_GEOLOCATION_OPTIONS: PositionOptions = {
  enableHighAccuracy: true,
  timeout: 10_000,
  maximumAge: 60_000,
};

export const CURATED_LOCATIONS: ReadonlyArray<CuratedLocation> = [
  {
    id: "bengaluru",
    city: "Bengaluru",
    region: "Karnataka",
    country: "India",
    countryCode: "IN",
    latitude: 12.9716,
    longitude: 77.5946,
    label: "Bengaluru, Karnataka, IN",
  },
  {
    id: "mumbai",
    city: "Mumbai",
    region: "Maharashtra",
    country: "India",
    countryCode: "IN",
    latitude: 19.076,
    longitude: 72.8777,
    label: "Mumbai, Maharashtra, IN",
  },
  {
    id: "new-delhi",
    city: "New Delhi",
    region: "Delhi",
    country: "India",
    countryCode: "IN",
    latitude: 28.6139,
    longitude: 77.209,
    label: "New Delhi, Delhi, IN",
  },
  {
    id: "london",
    city: "London",
    region: "England",
    country: "United Kingdom",
    countryCode: "GB",
    latitude: 51.5074,
    longitude: -0.1278,
    label: "London, England, GB",
  },
  {
    id: "new-york",
    city: "New York",
    region: "New York",
    country: "United States",
    countryCode: "US",
    latitude: 40.7128,
    longitude: -74.006,
    label: "New York, NY, US",
  },
  {
    id: "singapore",
    city: "Singapore",
    region: "Central Singapore",
    country: "Singapore",
    countryCode: "SG",
    latitude: 1.3521,
    longitude: 103.8198,
    label: "Singapore, SG",
  },
  {
    id: "zurich",
    city: "Zurich",
    region: "Zurich",
    country: "Switzerland",
    countryCode: "CH",
    latitude: 47.3769,
    longitude: 8.5417,
    label: "Zurich, CH",
  },
];

export function validateCoordinates(lat: unknown, lng: unknown): { latitude: number; longitude: number } | null {
  if (typeof lat !== "number" || typeof lng !== "number") return null;
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return null;
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return null;
  return { latitude: lat, longitude: lng };
}

export function isSecureGeolocationContext(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean(window.isSecureContext);
}

export function isGeolocationSupported(): boolean {
  return typeof navigator !== "undefined" && Boolean(navigator.geolocation?.getCurrentPosition);
}

export async function queryGeolocationPermission(): Promise<PermissionStateValue> {
  if (typeof navigator === "undefined" || !navigator.permissions?.query) {
    return "unsupported";
  }
  try {
    const status = await navigator.permissions.query({ name: "geolocation" });
    if (status.state === "granted" || status.state === "denied" || status.state === "prompt") {
      return status.state;
    }
    return "unsupported";
  } catch {
    return "unsupported";
  }
}

export interface BrowserPositionResult {
  latitude: number;
  longitude: number;
  accuracyMeters: number | null;
  timestampMs: number;
  approximate: boolean;
}

export class GeolocationRequestError extends Error {
  code: "PERMISSION_DENIED" | "POSITION_UNAVAILABLE" | "TIMEOUT" | "INVALID_COORDINATES";
  constructor(code: GeolocationRequestError["code"], message: string) {
    super(message);
    this.code = code;
  }
}

export function requestBrowserCurrentPosition(
  options: PositionOptions = DEFAULT_GEOLOCATION_OPTIONS
): Promise<BrowserPositionResult> {
  return new Promise((resolve, reject) => {
    if (!isGeolocationSupported()) {
      reject(new GeolocationRequestError("POSITION_UNAVAILABLE", "Browser geolocation is not supported."));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = validateCoordinates(pos?.coords?.latitude, pos?.coords?.longitude);
        if (!coords) {
          reject(
            new GeolocationRequestError(
              "INVALID_COORDINATES",
              "Browser returned invalid or out-of-range coordinates."
            )
          );
          return;
        }
        const rawAcc = pos.coords.accuracy;
        const accuracyMeters =
          typeof rawAcc === "number" && Number.isFinite(rawAcc) && rawAcc >= 0 ? rawAcc : null;
        const approximate =
          accuracyMeters === null || accuracyMeters > APPROXIMATE_ACCURACY_THRESHOLD_METERS;
        const timestampMs =
          typeof pos.timestamp === "number" && Number.isFinite(pos.timestamp) ? pos.timestamp : Date.now();
        resolve({
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracyMeters,
          timestampMs,
          approximate,
        });
      },
      (err) => {
        if (err.code === 1) {
          reject(
            new GeolocationRequestError(
              "PERMISSION_DENIED",
              "Location access was denied. Enable browser permission or choose a location manually."
            )
          );
          return;
        }
        if (err.code === 3) {
          reject(
            new GeolocationRequestError(
              "TIMEOUT",
              "Location detection timed out. Retry or select a location manually."
            )
          );
          return;
        }
        reject(
          new GeolocationRequestError(
            "POSITION_UNAVAILABLE",
            "Device location is currently unavailable. Try again or select a location manually."
          )
        );
      },
      options
    );
  });
}
