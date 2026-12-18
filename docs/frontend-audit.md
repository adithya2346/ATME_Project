# ENERGIX AI 4.0 · Phase 0 review

## Recovery and verification

The starting branch had no frontend manifest. Commit 4fd4723 removed the UI for backend deployment. On ux/energix-emerald the frontend was restored from 18ce5c3. A staged comparison against that revision found only two additions under frontend, .env.example and design-tokens.json. No application source, backend or model logic changed. The backend deployment may need a separate frontend build target.

Run from frontend with Node 26.13.1 and npm 11.4.1. npm ci installed 396 packages with deprecation warnings for ESLint 9 and whatwg-encoding. No baseline check failed after recovery.

| Command | Result |
| --- | --- |
| npm run lint | Passed |
| npm test -- --run | 57 passed in 20 files |
| npm run build | TypeScript and Vite passed |
| npx tsc --noEmit | Passed |

Vitest runs jsdom with Testing Library, a single worker and src/tests/setup.ts. These checks do not establish connectivity to FastAPI, Supabase or live models.

## Existing architecture

- React 19, TypeScript, Vite 6, Tailwind 3.4.17 range, PostCSS, local Geist and Geist Mono, Lucide and Recharts. App.tsx loads pages lazily. lib/router.ts uses browser history at /app/{page} with building and job query parameters. Preserve deep links when grouping secondary routes.
- AppShell, AuthScreen, OnboardingWizard, EnergixBrand, AnimatedNumber, RootErrorBoundary, RechartsEnergyChart, LocationWeatherCard and UI primitives already exist. Pages cover Overview, Consumption, Reports, Energy Intelligence, Forecasting, Savings, Anomalies, Circuit NILM, My Appliances, Industrial, Virtual Smart Meter, Buildings & Import, Live & Replay, Models and Settings.
- App state uses React hooks, useWorkspaceData, LocationWeatherContext and VirtualMeterContext. The meter owns simulation, running loads, alert transitions and capacity in memory. My Appliances stores a separate account-scoped inventory in localStorage.
- lib/api.ts and apiCore.ts wrap fetch with credentials, a public VITE_API_BASE_URL and CSRF header. The default Vite HTTP proxy targets 127.0.0.1 port 8000. Session restoration uses the server cookie and /auth/me. session.ts removes legacy browser tokens and derives a session key from user identity. The CSRF cookie has an in-memory fallback.

## FastAPI surface

Paths below are relative to /api/v1.

| Area | Existing routes |
| --- | --- |
| Session | POST /auth/login, /auth/register, /auth/logout and /auth/api-keys, GET /auth/me |
| History | GET /readings/{building_id}, GET /nilm/history/{building_id}, GET /virtual-meter/readings |
| Models | GET /models and /models/comparison, POST /forecast/generate, GET /forecast/{building_id}/latest, POST /nilm/inference, GET /nilm/latest/{building_id} |
| Analysis | POST /energy/analyze, GET /energy/analyze/{job_id}, POST /virtual-meter/analyze |
| Anomalies | GET /anomalies/{building_id}, PATCH /anomalies/{building_id}/{anomaly_id} |

The meter sends JSON to /api/v1/virtual-meter/ws with action reading, timestamp, meter_id, source, voltage, current, frequency, total_power_w, energy_kwh, maximum_capacity_w, overload and appliances containing appliance_id, name, status and power_w. Responses include connected, ack (timestamp, overload, excess_power_w, stored_count), analysis (data) and error (detail). POST /virtual-meter/readings provides fallback.

## Gaps and decisions

1. Replace the separate simulated inventory with a mapping from the saved inventory into the existing provider. Preserve user edits. Never automatically turn devices off.
2. Enable WebSocket upgrades on the Vite proxy and derive the socket origin from the page when the base is empty. Only report delivery after ack. Add bounded reconnect, cleanup and a shared session-expiry redirect. A server heartbeat would require agreement on a message type.
3. No dedicated persisted limits or notification inbox found. Proposed fallback pending approval is account-scoped local storage for limits, alert history and read state. Cross-device sync would need authenticated preferences and alerts routes. Confirm tenant isolation before exposing the shared virtual meter store to multiple users.
4. Weather uses a cached Open-Meteo client. Keep keyless requests or approve a backend geocoding and weather proxy with caching and rate limiting. No password-change route found. Add an authenticated change-password endpoint only after approval.
5. Existing combined analysis calls do not guarantee separate sequential progress. Verify model windows and independent input compatibility before implementing live and CSV runs. If necessary add per-step job status to the existing analysis response. Do not infer completion from elapsed time.
6. Validate integrated consumption against timestamp gaps, add per-device reporting and verify CSV/PDF exports. Retain older routes under secondary navigation. Test keyboard access, reduced motion and contrast during implementation.

## Design deliverables

The original reference was unavailable. An original static study replaces it for review. See [tokens](design-tokens.md), [JSON](../frontend/design-tokens.json), [HTML](design-reference/index.html) and the full-page captures below. Headless Edge reported document widths equal to all four viewports. These show the proposal, not a connected session. No backend changes were made.

[1440 × 900](design-reference/1440.png) · [1366 × 768](design-reference/1366.png) · [768 × 1024](design-reference/768.png) · [390 × 844](design-reference/390.png)

