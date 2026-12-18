export type LocationStatus =
  | "idle"
  | "requesting"
  | "granted"
  | "denied"
  | "unavailable"
  | "timeout"
  | "unsupported"
  | "insecure_context"
  | "manual"
  | "cleared";

export type LocationSource = "gps" | "manual" | null;

export type GeocodingStatus = "idle" | "pending" | "success" | "failed" | "unconfigured";

export type PermissionStateValue = "prompt" | "granted" | "denied" | "unsupported";

export interface CuratedLocation {
  id: string;
  city: string;
  region: string;
  country: string;
  countryCode: string;
  latitude: number;
  longitude: number;
  label: string;
}

export interface ReverseGeocodeResult {
  status: string;
  locality: string | null;
  city: string | null;
  region: string | null;
  country: string | null;
  country_code: string | null;
  place_label: string | null;
  provider: string;
}

export interface NormalizedWeather {
  providerName: string;
  providerUrl: string;
  license: string;
  status: "ok" | "partial";
  timezone: string | null;
  utcOffsetSeconds: number | null;
  modelTimeIso: string | null;
  fetchedAtMs: number;
  temperatureC: number | null;
  apparentTemperatureC: number | null;
  relativeHumidityPct: number | null;
  precipitationMm: number | null;
  rainMm: number | null;
  cloudCoverPct: number | null;
  windSpeedKmh: number | null;
  windDirectionDeg: number | null;
  compassDirection: string | null;
  wmoCode: number | null;
  conditionLabel: string;
  iconKey: string;
  missingFields: string[];
  stale: boolean;
}

export type WeatherStatus = "idle" | "loading" | "ready" | "stale" | "unavailable";

export interface LocationState {
  status: LocationStatus;
  source: LocationSource;
  latitude: number | null;
  longitude: number | null;
  accuracyMeters: number | null;
  positionTimestampMs: number | null;
  placeLabel: string | null;
  city: string | null;
  region: string | null;
  country: string | null;
  countryCode: string | null;
  permissionState: PermissionStateValue;
  geocodingStatus: GeocodingStatus;
  approximate: boolean;
  errorCode: string | null;
  errorMessage: string | null;
  revision: number;
  weatherAuthorized: boolean;
}
