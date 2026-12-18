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
  Sun,
  Thermometer,
  Wind,
} from "lucide-react";
import {
  OPEN_METEO_ATTRIBUTION,
  OPEN_METEO_HOMEPAGE,
} from "../../lib/weatherService";
import type {
  LocationState,
  NormalizedWeather,
} from "../../types/locationWeather";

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
      return (
        <CloudOff
          className="size-5 text-muted-foreground shrink-0"
          aria-hidden="true"
        />
      );
  }
}

export function formatLocationTimeLabel(
  tsMs: number | null,
  timeZone?: string | null,
): string {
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

function formatMetric(
  value: number | null | undefined,
  unit: string,
  decimals = 1,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Not available";
  }
  return `${value.toFixed(decimals)}${unit}`;
}

export function WeatherMetricsGrid({
  location,
  weather,
  weatherStatus,
  weatherError,
  detailsOpen,
  onToggleDetails,
  focusRing,
}: {
  location: LocationState;
  weather: NormalizedWeather;
  weatherStatus: string;
  weatherError: string | null;
  detailsOpen: boolean;
  onToggleDetails: () => void;
  focusRing: string;
}) {
  return (
    <div className="space-y-3">
      {weatherStatus === "stale" && (
        <div
          role="status"
          className="rounded-xl border border-signal/40 bg-signal/10 px-3 py-2 text-xs text-signal"
        >
          Last updated{" "}
          {formatLocationTimeLabel(weather.fetchedAtMs, weather.timezone)} — may
          be out of date.
        </div>
      )}
      {weatherError &&
        (weatherStatus === "ready" || weatherStatus === "stale") && (
          <div
            role="status"
            className="rounded-xl border border-signal/40 bg-signal/10 px-3 py-2 text-xs text-signal"
          >
            {weatherError}
          </div>
        )}
      {weather.status === "partial" && weather.missingFields.length > 0 && (
        <div
          role="status"
          className="rounded-xl border border-hairline bg-surface/60 px-3 py-2 text-xs text-muted-foreground"
        >
          Partial weather update — some metrics are currently unavailable from
          Open-Meteo.
        </div>
      )}

      <div className="wx-values">
        <div className="rounded-xl border border-hairline bg-background/60 p-3 flex items-center gap-3">
          <WeatherConditionIcon iconKey={weather.iconKey} />
          <div className="min-w-0">
            <div className="font-mono text-xl font-semibold tabular-nums text-foreground">
              {formatMetric(weather.temperatureC, " °C")}
            </div>
            <div className="text-xs text-muted-foreground break-words">
              {weather.conditionLabel}
            </div>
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

      <div className="wx-about">
        <a href={OPEN_METEO_HOMEPAGE} target="_blank" rel="noopener noreferrer">
          {OPEN_METEO_ATTRIBUTION}
        </a>
        <button
          type="button"
          aria-expanded={detailsOpen}
          onClick={onToggleDetails}
          className={`inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground ${focusRing}`}
        >
          {detailsOpen ? (
            <ChevronUp className="size-3.5" aria-hidden="true" />
          ) : (
            <ChevronDown className="size-3.5" aria-hidden="true" />
          )}
          <span>Location &amp; weather details</span>
        </button>

        {detailsOpen && (
          <dl className="w-full mt-2.5 grid gap-2 rounded-xl border border-hairline bg-background/50 p-3 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-muted-foreground">Cloud cover</dt>
              <dd className="font-mono tabular-nums">
                {formatMetric(weather.cloudCoverPct, "%", 0)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Wind direction</dt>
              <dd className="font-mono tabular-nums inline-flex items-center gap-1">
                <Compass
                  className="size-3 text-muted-foreground"
                  aria-hidden="true"
                />
                {weather.windDirectionDeg !== null
                  ? `${weather.windDirectionDeg.toFixed(0)}° (${weather.compassDirection ?? "N/A"})`
                  : "Not available"}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Rain</dt>
              <dd className="font-mono tabular-nums">
                {formatMetric(weather.rainMm, " mm")}
              </dd>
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
              <dd className="font-mono">
                {weather.timezone || "Not available"}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Model time</dt>
              <dd>{weather.modelTimeIso ?? "Not available"}</dd>
            </div>
          </dl>
        )}
      </div>
    </div>
  );
}
