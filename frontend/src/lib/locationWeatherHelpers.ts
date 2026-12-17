import { GeolocationRequestError } from "./locationService";
import type { CuratedLocation, LocationState } from "../types/locationWeather";

export function createInitialLocationState(revision = 0): LocationState {
  return {
    status: "idle",
    source: null,
    latitude: null,
    longitude: null,
    accuracyMeters: null,
    positionTimestampMs: null,
    placeLabel: null,
    city: null,
    region: null,
    country: null,
    countryCode: null,
    permissionState: "prompt",
    geocodingStatus: "idle",
    approximate: false,
    errorCode: null,
    errorMessage: null,
    revision,
    weatherAuthorized: false,
  };
}

export function buildCuratedLocationState(
  preset: CuratedLocation,
  latitude: number,
  longitude: number,
  revision: number,
  authorizeWeather: boolean
): LocationState {
  return {
    ...createInitialLocationState(revision),
    status: "manual",
    source: "manual",
    latitude,
    longitude,
    accuracyMeters: null,
    positionTimestampMs: Date.now(),
    placeLabel: preset.label,
    city: preset.city,
    region: preset.region,
    country: preset.country,
    countryCode: preset.countryCode,
    geocodingStatus: "success",
    approximate: false,
    revision,
    weatherAuthorized: authorizeWeather,
  };
}

export function applyGeolocationFailure(prev: LocationState, err: unknown, rev: number): LocationState {
  if (err instanceof GeolocationRequestError) {
    const nextStatus =
      err.code === "PERMISSION_DENIED"
        ? "denied"
        : err.code === "TIMEOUT"
        ? "timeout"
        : "unavailable";
    return {
      ...prev,
      status: nextStatus,
      permissionState: err.code === "PERMISSION_DENIED" ? "denied" : prev.permissionState,
      errorCode: err.code,
      errorMessage: err.message,
      revision: rev,
    };
  }
  return {
    ...prev,
    status: "unavailable",
    errorCode: "POSITION_UNAVAILABLE",
    errorMessage: "Unable to determine device position.",
    revision: rev,
  };
}
