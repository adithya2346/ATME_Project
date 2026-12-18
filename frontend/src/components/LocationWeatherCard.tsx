import { useState } from "react";
import { MapPin, RefreshCw, Trash2 } from "lucide-react";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { ManualLocationForm } from "./location/ManualLocationForm";
import { WeatherMetricsGrid, formatLocationTimeLabel } from "./location/WeatherMetricsGrid";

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

  const hasActiveLocation = location.status === "granted" || location.status === "manual";
  const isDetecting = location.status === "requesting";
  const focusRing =
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-glow focus-visible:ring-offset-1 focus-visible:ring-offset-background";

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

  return (
    <section aria-label="User location and local weather" className="glass-panel rounded-3xl p-5 space-y-4">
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
              {isDetecting
                ? "Detecting…"
                : location.status === "denied" || location.status === "timeout" || location.status === "unavailable"
                ? "Retry Location"
                : "Enable Location"}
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
                  Updated {formatLocationTimeLabel(location.positionTimestampMs, weather?.timezone)}
                  {weatherStatus === "ready" && weather?.modelTimeIso && ` · Weather model time: ${weather.modelTimeIso}`}
                </div>
              </div>

              {location.errorMessage && <span className="text-[11px] text-signal">{location.errorMessage}</span>}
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
              <WeatherMetricsGrid
                location={location}
                weather={weather}
                weatherStatus={weatherStatus}
                weatherError={weatherError}
                detailsOpen={detailsOpen}
                onToggleDetails={() => setDetailsOpen((d) => !d)}
                focusRing={focusRing}
              />
            )}
          </div>
        )}

        {manualOpen && (
          <ManualLocationForm
            focusRing={focusRing}
            onSelectCurated={selectCuratedLocation}
            onSelectCoordinates={selectManualCoordinates}
            onSetLabelOnly={setManualLabelOnly}
            onDone={() => setManualOpen(false)}
          />
        )}
      </div>
    </section>
  );
}
