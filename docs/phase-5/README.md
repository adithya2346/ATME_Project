# Phase 5 · Location and local weather

Overview and Settings use the same session location. Select Enable Location for a one-time browser request, choose a preset, enter coordinates, or use a label without weather. Location is cleared on sign-out and is not saved in browser storage. Weather is informational and does not change energy forecasts.

## Maps and providers

- Show map loads Leaflet on demand. The approximate marker uses coordinates rounded to two decimal places. The map supports panning, zoom, keyboard navigation and recentering. Closing it releases the map instance. It has a retry state for tile failure and a coverage message for polar latitudes.
- Map requests use standard OpenStreetMap tiles with visible attribution, normal browser caching and no offline prefetch. See the [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/). Tile availability is best effort.
- The existing authenticated FastAPI reverse-geocoding endpoint resolves coarse city, region and country labels when GOOGLE_GEOCODING_API_KEY is configured on the server. It already deduplicates results for 15 seconds. No direct Nominatim requests or new server secrets are needed. Street addresses remain outside the existing privacy contract.
- Open-Meteo receives rounded coordinates. Automatic refresh runs every 15 minutes while visible. The app pauses timers while hidden, checks for overdue updates when visible again, and resumes after reconnecting. It respects Retry-After and keeps the existing ten-minute cache and one-hour stale data ceiling.

## Browser checks

The production frontend ran in Edge with an isolated test session. No personal GPS position was used. Denied permission, the manual city selector, the Bengaluru preset, live Open-Meteo responses, real map tiles, recenter, clear location, Settings, offline status and online recovery were exercised. Google geocoding success and missing configuration were checked with test fixtures. The production key and live sign-in were not tested.

| View | Captures |
| --- | --- |
| Map and weather | [1440 × 900](weather1440.png) · [1366 × 768](weather1366.png) · [768 × 1024](weather768.png) · [390 × 844](weather390.png) |
| Fallbacks | [Permission denied](denied.png) · [Manual entry](manual.png) · [Offline](offline.png) |

## Changes

From frontend, npm run lint, npx tsc --noEmit and npm run build passed. npm test -- --run passed 70 tests in 24 files. Checks included hidden-tab scheduling, recovery after reconnecting, delayed map loading and Retry-After handling.

Under frontend, package.json and package-lock.json add Leaflet and its types. Under src, App.tsx exposes the location override in Settings. LocationWeatherCard.tsx, location/ManualLocationForm.tsx, location/WeatherMetricsGrid.tsx, location/AreaMap.tsx and location/leaflet.ts are in components. Other changes are weather.css, context/LocationWeatherContext.tsx, lib/weatherService.ts and tests/WeatherRefresh.test.tsx. FastAPI, AI models and database files are unchanged.

