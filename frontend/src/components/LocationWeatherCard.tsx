import React, { useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudOff,
  CloudRain,
  CloudSnow,
  CloudSun,
  Compass,
  Droplets,
  MapPin,
  RefreshCw,
  Sun,
  Thermometer,
  Trash2,
  Wind,
} from "lucide-react";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { CURATED_LOCATIONS } from "../lib/locationService";
import { OPEN_METEO_ATTRIBUTION, OPEN_METEO_HOMEPAGE } from "../lib/weatherService";

function WeatherConditionIcon({ iconKey }: { iconKey: string }) {
  const cls = "size-5 text-glow shrink-0";
  switch (iconKey) {
    case "clear":
      return <Sun className={cls} aria-hidden="true" />;
    case "partly_cloudy":
      return <CloudSun className={cls} aria-hidden="true" />;
    case "cloudy":
      return <Cloud className={cls} aria-hidden="true" />;
    case "fog":
      return <CloudFog className={cls} aria-hidden="true" />;
    case "drizzle":
      return <CloudDrizzle className={cls} aria-hidden="true" />;
    case "rain":
    case "rain_heavy":
    case "showers":
      return <CloudRain className={cls} aria-hidden="true" />;
    case "sleet":
    case "snow":
      return <CloudSnow className={cls} aria-hidden="true" />;
    case "thunderstorm":
      return <CloudLightning className={cls} aria-hidden="true" />;
    default:
      return <CloudOff className="size-5 text-muted-foreground shrink-0" aria-hidden="true" />;
  }
}

function formatTimeLabel(tsMs: number | null, timeZone?: string | null): string {
  if (!tsMs || !Number.isFinite(tsMs)) return "Not available";
  try {
    return new Intl.DateTimeFormat(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      ...(timeZone ? { timeZone } : {}),
    }).format(new Date(tsMs));
  } catch {
    return new Date(tsMs).toLocaleTimeString();
  }
}

function formatMetric(value: number | null | undefined, unit: string, decimals = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Not available";
  }
  return `${value.toFixed(decimals)}${unit}`;
}

export default function LocationWeatherCard({ selectedBuildingLabel }: { selectedBuildingLabel?: string }) {
  const {
    location,
    weather,
    weatherStatus,
    weatherError,
    requestLocation,
    refreshWeather,
    selectCuratedLocation,
    selectManualCoordinates,
    setManualLabelOnly,
    clearLocation,
  } = useLocationWeather();

  const [manualOpen, setManualOpen] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [manualMode, setManualMode] = useState<"curated" | "coords" | "label">("curated");
  const [selectedPresetId, setSelectedPresetId] = useState(CURATED_LOCATIONS[0].id);
  const [latInput, setLatInput] = useState("");
  const [lngInput, setLngInput] = useState("");
  const [labelInput, setLabelInput] = useState("");
  const [manualError, setManualError] = useState<string | null>(null);

  const hasActiveLocation = location.status === "granted" || location.status === "manual";
  const isDetecting = location.status === "requesting";
  const focusRing = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-glow focus-visible:ring-offset-1 focus-visible:ring-offset-background";

  const statusText = (() => {
    if (location.status === "requesting") return "Detecting location…";
    if (location.status === "denied") return "Location access is disabled.";
    if (location.status === "manual") return "Manually selected location";
    if (location.status === "granted") {
      if (location.geocodingStatus === "failed" || location.geocodingStatus === "unconfigured") {
        return "Location detected, address unavailable.";
      }
      return "Location detected";
    }
    if (location.status === "insecure_context") return "HTTPS required for browser location";
    if (location.status === "unsupported") return "Browser geolocation unsupported";
    if (location.status === "timeout" || location.status === "unavailable") return "Location unavailable";
    return "Location not enabled";
  })();

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualError(null);
    if (manualMode === "curated") {
      const preset = CURATED_LOCATIONS.find((c) => c.id === selectedPresetId);
      if (preset) {
        selectCuratedLocation(preset, true);
        setManualOpen(false);
      }
      return;
    }
    if (manualMode === "coords") {
      const lat = Number(latInput);
      const lng = Number(lngInput);
      if (!latInput.trim() || !lngInput.trim() || !Number.isFinite(lat) || !Number.isFinite(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
        setManualError("Enter finite coordinates: latitude [-90, 90], longitude [-180, 180].");
        return;
      }
      await selectManualCoordinates(lat, lng, { label: labelInput.trim() || undefined, authorizeWeather: true });
      setLabelInput("");
      setManualOpen(false);
      return;
    }
    if (!labelInput.trim()) {
      setManualError("Enter a city or region label.");
      return;
    }
    setManualLabelOnly(labelInput);
    setLabelInput("");
    setManualOpen(false);
  };

  return (
    <section
      aria-label="User location and local weather"
      className="glass-panel rounded-3xl p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <MapPin className="size-4 text-glow shrink-0" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-foreground">My Location &amp; Live Local Weather</h2>
            <span className="rounded-full border border-hairline bg-surface/60 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
              {statusText}
            </span>
            {location.status === "granted" && location.approximate && (
              <span className="rounded-full border border-signal/40 bg-signal/10 px-2 py-0.5 text-[10px] text-signal">
                Approximate position
              </span>
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            Informational user weather only — independent of {selectedBuildingLabel ? `selected building (${selectedBuildingLabel})` : "building analysis"} and never alters forecasts or savings calculations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {!hasActiveLocation ? (
            <button
              type="button"
              disabled={isDetecting}
              onClick={() => void requestLocation({ authorizeWeather: true })}
              className={`rounded-xl bg-glow px-3.5 py-1.5 font-semibold text-black hover:opacity-90 disabled:opacity-50 ${focusRing}`}
            >
              {isDetecting ? "Detecting…" : location.status === "denied" || location.status === "timeout" || location.status === "unavailable" ? "Retry Location" : "Enable Location"}
            </button>
          ) : (
            <>
              <button
                type="button"
                disabled={isDetecting}
                onClick={() => void requestLocation({ authorizeWeather: true })}
                aria-label="Refresh location"
                className={`inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-1.5 hover:border-glow/40 disabled:opacity-50 ${focusRing}`}
              >
                <RefreshCw className="size-3.5" aria-hidden="true" /> Refresh Location
              </button>
              {location.weatherAuthorized && location.latitude !== null && (
                <button
                  type="button"
                  disabled={weatherStatus === "loading"}
                  onClick={() => void refreshWeather({ force: true })}
                  aria-label="Refresh weather"
                  className={`inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-1.5 hover:border-glow/40 disabled:opacity-50 ${focusRing}`}
                >
                  <RefreshCw className="size-3.5" aria-hidden="true" /> Refresh Weather
                </button>
              )}
              <button
                type="button"
                onClick={clearLocation}
                aria-label="Clear location"
                className={`inline-flex items-center gap-1 rounded-xl border border-hairline px-3 py-1.5 text-muted-foreground hover:text-destructive hover:border-destructive/40 ${focusRing}`}
              >
                <Trash2 className="size-3.5" aria-hidden="true" /> Clear Location
              </button>
            </>
          )}
          <button
            type="button"
            aria-expanded={manualOpen}
            onClick={() => setManualOpen((v) => !v)}
            className={`rounded-xl border border-hairline px-3 py-1.5 text-foreground hover:border-glow/40 ${focusRing}`}
          >
            Choose Location Manually
          </button>
        </div>
      </div>

      <div aria-live="polite" className="space-y-3">
        {(location.status === "idle" || location.status === "cleared") && (
          <div className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs space-y-1.5">
            <p className="font-medium text-foreground">Enable location to view local weather and location information.</p>
            <p className="text-muted-foreground">
              When enabled, your browser position is kept in memory only (never stored in cookies or local storage). Reverse geocoding resolves coarse city/region server-side when configured, and weather queries send coordinates rounded to two decimal places to Open-Meteo.
            </p>
          </div>
        )}

        {location.status === "requesting" && (
          <div role="status" className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs text-muted-foreground">
            Requesting browser location permission and current coordinates…
          </div>
        )}

        {(location.status === "denied" ||
          location.status === "insecure_context" ||
          location.status === "unsupported" ||
          location.status === "timeout" ||
          location.status === "unavailable") && (
          <div role="status" className="rounded-2xl border border-signal/35 bg-signal/10 p-4 text-xs space-y-1.5">
            <p className="font-medium text-foreground">{statusText}</p>
            <p className="text-muted-foreground">
              {location.errorMessage ||
                "Enable browser location permission for this site in browser settings, or choose a location manually below."}
            </p>
          </div>
        )}

        {hasActiveLocation && (
          <div className="rounded-2xl border border-hairline bg-card/65 p-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-sm font-semibold text-foreground break-words">
                  {location.placeLabel ||
                    ([location.city, location.region, location.countryCode].filter(Boolean).join(", ") ||
                      (location.status === "granted" ? "Location detected, address unavailable." : "Selected coordinates"))}
                </div>
                <div className="text-[11px] text-muted-foreground mt-0.5">
                  Updated {formatTimeLabel(location.positionTimestampMs, weather?.timezone)}
                  {weatherStatus === "ready" && weather?.modelTimeIso && ` · Weather model time: ${weather.modelTimeIso}`}
                </div>
              </div>

              {location.errorMessage && (
                <span className="text-[11px] text-signal">{location.errorMessage}</span>
              )}
            </div>

            {!location.weatherAuthorized && (
              <p className="text-xs text-muted-foreground">
                Manual label set without verified coordinates — weather lookup skipped to avoid fabricating location data.
              </p>
            )}

            {location.weatherAuthorized && weatherStatus === "loading" && (
              <div role="status" aria-label="Loading local weather" className="grid gap-3 sm:grid-cols-4 animate-pulse">
                <div className="h-14 rounded-xl bg-surface/60" />
                <div className="h-14 rounded-xl bg-surface/60" />
                <div className="h-14 rounded-xl bg-surface/60" />
                <div className="h-14 rounded-xl bg-surface/60" />
              </div>
            )}

            {location.weatherAuthorized && weatherStatus === "unavailable" && (
              <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-destructive/35 bg-destructive/10 p-3 text-xs">
                <span>Weather is unavailable right now.{weatherError ? ` (${weatherError})` : ""}</span>
                <button
                  type="button"
                  onClick={() => void refreshWeather({ force: true })}
                  className={`rounded-lg border border-hairline px-2.5 py-1 text-foreground hover:border-glow/40 ${focusRing}`}
                >
                  Retry
                </button>
              </div>
            )}

            {location.weatherAuthorized && (weatherStatus === "ready" || weatherStatus === "stale") && weather && (
              <div className="space-y-3">
                {weatherStatus === "stale" && (
                  <div role="status" className="rounded-xl border border-signal/40 bg-signal/10 px-3 py-2 text-xs text-signal">
                    Last updated {formatTimeLabel(weather.fetchedAtMs, weather.timezone)} — may be out of date.
                  </div>
                )}
                {weatherError && weatherStatus === "ready" && (
                  <div role="status" className="rounded-xl border border-signal/40 bg-signal/10 px-3 py-2 text-xs text-signal">
                    {weatherError}
                  </div>
                )}
                {weather.status === "partial" && weather.missingFields.length > 0 && (
                  <div role="status" className="rounded-xl border border-hairline bg-surface/60 px-3 py-2 text-xs text-muted-foreground">
                    Partial weather update — some metrics are currently unavailable from Open-Meteo.
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  <div className="rounded-xl border border-hairline bg-background/60 p-3 flex items-center gap-3">
                    <WeatherConditionIcon iconKey={weather.iconKey} />
                    <div className="min-w-0">
                      <div className="font-mono text-xl font-semibold tabular-nums text-foreground">
                        {formatMetric(weather.temperatureC, " °C")}
                      </div>
                      <div className="text-xs text-muted-foreground break-words">{weather.conditionLabel}</div>
                    </div>
                  </div>
                  <div className="rounded-xl border border-hairline bg-background/60 p-3">
                    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      <Thermometer className="size-3.5" aria-hidden="true" /> Feels like
                    </div>
                    <div className="mt-1 font-mono text-sm font-medium tabular-nums">
                      {formatMetric(weather.apparentTemperatureC, " °C")}
                    </div>
                  </div>
                  <div className="rounded-xl border border-hairline bg-background/60 p-3">
                    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      <Droplets className="size-3.5" aria-hidden="true" /> Humidity
                    </div>
                    <div className="mt-1 font-mono text-sm font-medium tabular-nums">
                      {formatMetric(weather.relativeHumidityPct, "%", 0)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-hairline bg-background/60 p-3">
                    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      <Wind className="size-3.5" aria-hidden="true" /> Wind speed
                    </div>
                    <div className="mt-1 font-mono text-sm font-medium tabular-nums">
                      {formatMetric(weather.windSpeedKmh, " km/h")}
                    </div>
                  </div>
                  <div className="rounded-xl border border-hairline bg-background/60 p-3">
                    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      <CloudRain className="size-3.5" aria-hidden="true" /> Precipitation
                    </div>
                    <div className="mt-1 font-mono text-sm font-medium tabular-nums">
                      {formatMetric(weather.precipitationMm, " mm")}
                    </div>
                  </div>
                </div>

                <div>
                  <button
                    type="button"
                    aria-expanded={detailsOpen}
                    onClick={() => setDetailsOpen((d) => !d)}
                    className={`inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground ${focusRing}`}
                  >
                    {detailsOpen ? <ChevronUp className="size-3.5" aria-hidden="true" /> : <ChevronDown className="size-3.5" aria-hidden="true" />}
                    <span>Location &amp; weather details</span>
                  </button>

                  {detailsOpen && (
                    <dl className="mt-2.5 grid gap-2 rounded-xl border border-hairline bg-background/50 p-3 text-xs sm:grid-cols-3">
                      <div>
                        <dt className="text-muted-foreground">Cloud cover</dt>
                        <dd className="font-mono tabular-nums">{formatMetric(weather.cloudCoverPct, "%", 0)}</dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Wind direction</dt>
                        <dd className="font-mono tabular-nums inline-flex items-center gap-1">
                          <Compass className="size-3 text-muted-foreground" aria-hidden="true" />
                          {weather.windDirectionDeg !== null
                            ? `${weather.windDirectionDeg.toFixed(0)}° (${weather.compassDirection ?? "N/A"})`
                            : "Not available"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Rain</dt>
                        <dd className="font-mono tabular-nums">{formatMetric(weather.rainMm, " mm")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Location accuracy</dt>
                        <dd className="font-mono tabular-nums">
                          {location.source === "manual"
                            ? "Manual entry"
                            : location.accuracyMeters !== null
                            ? `±${Math.round(location.accuracyMeters)} m`
                            : "Not available"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Weather timezone</dt>
                        <dd className="font-mono">{weather.timezone || "Not available"}</dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Provider &amp; license</dt>
                        <dd>
                          <a
                            href={OPEN_METEO_HOMEPAGE}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={`text-glow underline-offset-2 hover:underline ${focusRing}`}
                          >
                            {OPEN_METEO_ATTRIBUTION}
                          </a>{" "}
                          ({weather.license}, model estimate)
                        </dd>
                      </div>
                    </dl>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {manualOpen && (
          <form onSubmit={handleManualSubmit} className="rounded-2xl border border-hairline bg-card/75 p-4 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                aria-pressed={manualMode === "curated"}
                onClick={() => setManualMode("curated")}
                className={`rounded-lg px-2.5 py-1 border ${manualMode === "curated" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
              >
                Verified City Presets
              </button>
              <button
                type="button"
                aria-pressed={manualMode === "coords"}
                onClick={() => setManualMode("coords")}
                className={`rounded-lg px-2.5 py-1 border ${manualMode === "coords" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
              >
                Coordinates
              </button>
              <button
                type="button"
                aria-pressed={manualMode === "label"}
                onClick={() => setManualMode("label")}
                className={`rounded-lg px-2.5 py-1 border ${manualMode === "label" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
              >
                Label Only (No Weather)
              </button>
            </div>

            {manualMode === "curated" && (
              <div className="flex flex-wrap items-end gap-2">
                <label className="space-y-1 flex-1 min-w-[200px]">
                  <span>Select verified location</span>
                  <select
                    aria-label="Verified city preset"
                    value={selectedPresetId}
                    onChange={(e) => setSelectedPresetId(e.target.value)}
                    className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
                  >
                    {CURATED_LOCATIONS.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </label>
                <button type="submit" className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}>
                  Apply Location
                </button>
              </div>
            )}

            {manualMode === "coords" && (
              <div className="grid gap-2 sm:grid-cols-4 items-end">
                <label className="space-y-1">
                  <span>Latitude (-90..90)</span>
                  <input
                    aria-label="Manual latitude"
                    value={latInput}
                    onChange={(e) => setLatInput(e.target.value)}
                    placeholder="12.97"
                    className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
                  />
                </label>
                <label className="space-y-1">
                  <span>Longitude (-180..180)</span>
                  <input
                    aria-label="Manual longitude"
                    value={lngInput}
                    onChange={(e) => setLngInput(e.target.value)}
                    placeholder="77.59"
                    className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
                  />
                </label>
                <label className="space-y-1">
                  <span>Optional label</span>
                  <input
                    aria-label="Manual location optional label"
                    value={labelInput}
                    onChange={(e) => setLabelInput(e.target.value)}
                    placeholder="Campus / Home"
                    className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
                  />
                </label>
                <button type="submit" className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}>
                  Apply Coordinates
                </button>
              </div>
            )}

            {manualMode === "label" && (
              <div className="flex flex-wrap items-end gap-2">
                <label className="space-y-1 flex-1 min-w-[200px]">
                  <span>City or region label (displays label without fabricating weather)</span>
                  <input
                    aria-label="Manual city label"
                    value={labelInput}
                    onChange={(e) => setLabelInput(e.target.value)}
                    placeholder="e.g. Mysuru"
                    className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
                  />
                </label>
                <button type="submit" className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}>
                  Set Label Only
                </button>
              </div>
            )}

            {manualError && <p role="alert" className="text-destructive">{manualError}</p>}
          </form>
        )}
      </div>
    </section>
  );
}
