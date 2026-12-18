import { useState } from "react";
import {
  CloudSun,
  LocateFixed,
  MapPin,
  RefreshCw,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useLocationWeather } from "../context/LocationWeatherContext";
import { ManualLocationForm } from "./location/ManualLocationForm";
import {
  WeatherMetricsGrid,
  formatLocationTimeLabel,
} from "./location/WeatherMetricsGrid";
import { AreaMap } from "./location/AreaMap";
import "../weather.css";

export default function LocationWeatherCard({
  selectedBuildingLabel,
}: {
  selectedBuildingLabel?: string;
}) {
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
  const {
    latitude,
    longitude,
    status,
    placeLabel,
    weatherAuthorized,
    geocodingStatus,
  } = location;
  const active = status === "granted" || status === "manual";
  const detecting = status === "requesting";
  const failed =
    !active && !detecting && status !== "idle" && status !== "cleared";
  const hasPoint = latitude !== null && longitude !== null;
  const area =
    placeLabel ||
    [location.city, location.region, location.countryCode]
      .filter(Boolean)
      .join(", ") ||
    (geocodingStatus === "pending"
      ? "Looking up area…"
      : status === "granted"
        ? "Location detected, address unavailable."
        : "Selected coordinates");
  const permission = () => {
    setDetailsOpen(false);
    setManualOpen(false);
    void requestLocation({ authorizeWeather: true });
  };
  const reset = () => {
    setManualOpen(false);
    setDetailsOpen(false);
    clearLocation();
  };
  const retry = () => void refreshWeather({ force: true });
  return (
    <section className="wx" aria-label="User location and local weather">
      <header className="wx-head">
        <h2>
          <CloudSun size={21} />
          Local weather
        </h2>
        {active && (
          <div className="wx-icons">
            {weatherAuthorized && hasPoint && (
              <button
                title="Refresh weather"
                aria-label="Refresh weather"
                disabled={weatherStatus === "loading"}
                onClick={retry}
              >
                <RefreshCw size={17} />
              </button>
            )}
            <button
              title="Clear location"
              aria-label="Clear location"
              onClick={reset}
            >
              <Trash2 size={17} />
            </button>
          </div>
        )}
      </header>
      {!active && (
        <div className="wx-intro">
          {failed ? (
            <div role="status" className="wx-warning">
              <TriangleAlert size={18} />
              <div>
                {status === "denied" && <b>Location access is disabled.</b>}
                {location.errorMessage ||
                  "Unable to detect your position. Select a location manually."}
              </div>
            </div>
          ) : detecting ? (
            <div role="status">Waiting for browser location…</div>
          ) : (
            <p>
              Enable location to view local weather and location information.
            </p>
          )}
        </div>
      )}
      {active && (
        <div className="wx-position">
          <div className="wx-city">
            <MapPin size={17} />
            <h3>{area}</h3>
          </div>
          <div className="wx-source">
            {status === "manual"
              ? "Manually selected location"
              : location.approximate
                ? "Approximate position"
                : "Browser location"}
          </div>
          {location.errorMessage && (
            <span className="wx-warning" role="status">
              {location.errorMessage}
            </span>
          )}
          {weatherAuthorized && hasPoint ? (
            <div className="wx-content">
              {weatherStatus === "loading" && (
                <div role="status" className="wx-loading">
                  Updating weather…
                </div>
              )}
              {weatherStatus === "unavailable" && (
                <div className="wx-warning" role="alert">
                  <span>Weather is unavailable right now. {weatherError}</span>
                  <button onClick={retry}>Retry</button>
                </div>
              )}
              {weather && (
                <WeatherMetricsGrid
                  location={location}
                  weather={weather}
                  weatherStatus={weatherStatus}
                  weatherError={weatherError}
                  detailsOpen={detailsOpen}
                  onToggleDetails={() => setDetailsOpen((v) => !v)}
                  focusRing=""
                />
              )}
              <AreaMap
                key={location.revision}
                latitude={latitude}
                longitude={longitude}
              />
              <div className="wx-caption">
                {weather && (
                  <>
                    Updated{" "}
                    {formatLocationTimeLabel(
                      weather.fetchedAtMs,
                      weather.timezone,
                    )}{" "}
                    {weather.timezone} ·{" "}
                  </>
                )}
                Refreshes every 15 minutes while visible
              </div>
            </div>
          ) : (
            <p>
              Label only. Choose a city or coordinates to see weather and a map.
            </p>
          )}
        </div>
      )}
      <div className="wx-actions">
        <button
          className={active ? "wx-button" : "wx-button wx-primary"}
          disabled={detecting}
          onClick={permission}
          aria-label={status === "granted" ? "Refresh location" : undefined}
        >
          <LocateFixed size={17} />
          {detecting
            ? "Detecting…"
            : active
              ? status === "granted"
                ? "Refresh location"
                : "Use my location"
              : failed
                ? "Retry Location"
                : "Enable Location"}
        </button>
        <button
          className="wx-button"
          aria-expanded={manualOpen}
          onClick={() => setManualOpen((v) => !v)}
        >
          <MapPin size={16} />
          Choose Location Manually
        </button>
      </div>
      {manualOpen && (
        <ManualLocationForm
          focusRing=""
          onSelectCurated={selectCuratedLocation}
          onSelectCoordinates={selectManualCoordinates}
          onSetLabelOnly={setManualLabelOnly}
          onDone={() => {
            setManualOpen(false);
            setDetailsOpen(false);
          }}
        />
      )}
      <details className="wx-privacy">
        <summary>Location and data use</summary>
        <p>
          Browser and entered coordinates go to the server for an area name.
          Open-Meteo receives coordinates rounded to two decimals. Opening the
          map requests tiles for that area from OpenStreetMap.
        </p>
        <p>
          Location stays in this session. Weather does not change forecasts or
          savings for {selectedBuildingLabel || "your building"}.
        </p>
      </details>
    </section>
  );
}
