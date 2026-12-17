# GPS Location & Live Weather Intelligence — Architecture

## 1. System Overview & Architectural Boundaries

Location & Live Weather Intelligence extends the active React SPA (`frontend/`) and FastAPI backend (`api/`) without altering any energy forecasting model (`model/`, `universal/`), appliance disaggregation (`nilm/`), or optimization/recommendation calculation (`recommend/`).

```mermaid
flowchart LR
  User["User Explicit Action"] --> UI["LocationWeatherCard (OverviewPage)"]
  UI --> Ctx["LocationWeatherContext (In-Memory State + Revision Guard)"]
  Ctx -->|navigator.geolocation.getCurrentPosition| Geo["Browser Geolocation & Permissions APIs"]
  Ctx -->|POST /api/v1/location/reverse-geocode (Bearer JWT)| Proxy["FastAPI location_routes.py"]
  Proxy -->|HTTPS + GOOGLE_GEOCODING_API_KEY| Google["Google Geocoding API"]
  Ctx -->|Manual Verified Coordinates / Preset| Ctx
  Ctx -->|2-dec Rounded Lat/Lng + LRU/Dedup/Cooldown| WeatherSvc["WeatherService (weatherService.ts)"]
  WeatherSvc -->|Keyless HTTPS GET| OpenMeteo["Open-Meteo /v1/forecast (CC BY 4.0)"]
```

## 2. Four Strictly Separated Concepts
1. **My Location (`location` in `LocationWeatherContext`):** User's current browser-derived GPS/network position or manually chosen location. Held strictly in React memory (`useState`).
2. **Selected Building (`selectedBid` in `App.tsx`):** Facility currently analyzed for historical/forecast consumption and recommendations.
3. **Building Location (`Building.timezone` / `model_building_code`):** Facility metadata stored in PostgreSQL; unaffected when user sets or clears `My Location`.
4. **Weather Location (`roundCoordinate2(lat), roundCoordinate2(lng)`):** Privacy-reduced 2-decimal-place coordinates sent exclusively to Open-Meteo.

## 3. State Lifecycle & Transitions
- **Location Status:** `idle -> requesting -> granted | denied | timeout | unavailable | unsupported | insecure_context` OR `manual` OR `cleared`.
- **Geocoding Status:** `idle -> pending -> success | failed | unconfigured` (failure never invalidates acquired coordinates).
- **Weather Status:** `idle -> loading -> ready | stale | unavailable`.
- **Race & Consent Isolation:** Every state mutation increments a monotonic `revisionRef`. Concurrent `requestLocation` clicks are ignored (`inFlightRef`), GPS refreshes enforce a `30s` cooldown, weather requests use `AbortController` + in-flight deduplication + bounded `20`-entry LRU (`10 min` fresh TTL, `60 min` max stale window, `30s` manual refresh cooldown, max `1` retry for transient `5xx`/network errors), and `clearLocation()` or auth token change aborts active fetches, clears weather cache, and discards any late-arriving callbacks.

## 4. API & Data Contracts
- **`POST /api/v1/location/reverse-geocode` (`api/location_routes.py`):** Requires `require_auth` (`Bearer JWT` / `X-API-Key`), validates `latitude` `[-90, 90]` & `longitude` `[-180, 180]` (`extra="forbid"`, rejects booleans, strings, `NaN`, `Infinity`), returns coarse `{status, locality, city, region, country, country_code, place_label, provider}` or `503` when `GOOGLE_GEOCODING_API_KEY` is unconfigured.
- **`WeatherService` (`frontend/src/lib/weatherService.ts`):** Queries `https://api.open-meteo.com/v1/forecast` (`temperature_2m`, `relative_humidity_2m`, `apparent_temperature`, `precipitation`, `rain`, `weather_code`, `cloud_cover`, `wind_speed_10m`, `wind_direction_10m`, `temperature_unit=celsius`, `wind_speed_unit=kmh`, `precipitation_unit=mm`, `timezone=auto`, `timeformat=iso8601`). Missing fields remain explicit `null` (rendered as `"Not available"`); valid `0` values (`0.0 mm`) are preserved.
