# Test & Verification Evidence Log

## Stage 0 — Baseline (Commit `785ef36`, Branch `fix/energix-v2-remediation`)
- **Tool Versions:** Node `v26.13.1`, npm `11.4.1`, Python `3.11.16`, Chrome `159.0.8154.107`, Edge `159.0.4402.55`. Missing on host: `pip-audit`/`safety`, `playwright`, `axe-core`, Firefox, Safari, Lighthouse.
- **Stage 0 Baselines Captured (`<artifactDir>/scratch/`):**
  - OpenAPI paths: `74` (`stage0_openapi.json`)
  - ML Hourly baseline (`stage0_ml_baseline.json`): `next_24h_total_kwh = 17130.339`, `next_7d_total_kwh = 126115.54`, `nilm_status = INSUFFICIENT_RESOLUTION`, `rec_saving_kwh = 60088.2`
  - ML UCI 1-min baseline: `next_24h_total_kwh = 59.163`, `nilm_status = ELIGIBLE` (`kitchen_submeter: 3.2427`, `laundry_submeter: 4.175`, `hvac_water_heater: 12.8601`, `unallocated_residual: 38.8469`), `rec_saving_kwh = 69.6`
  - Baseline screenshots saved: `stage0_auth.png`, `stage0_overview.png`, `stage0_energy_intelligence.png`
- **Backend pytest (`.\model\.venv\Scripts\python.exe -m pytest -q`):** `213 passed, 1 warning in 53.47s`
- **Stage 0 Core Journey Smoke (`.\model\.venv\Scripts\python.exe -m pytest tests/test_core_journey_e2e.py -v`):** `1 passed in 6.48s`
- **Streamlit dashboard (`.\model\.venv\Scripts\python.exe -m pytest dashboard/tests -q`):** `36 passed in 3.53s`
- **Frontend Isolated Baseline (`tsc --noEmit`, `eslint`, `vitest`, `vite build`, `npm audit`):**
  - `npx tsc --noEmit`: 0 errors
  - `npm run lint`: 0 errors
  - `npm run test -- --run`: `8 files, 24 passed (20.19s)`
  - `npm run build`: clean (`4.62s`, `vendor-charts` `475.18 kB`, `vendor-react` `229.45 kB`, `index` `38.82 kB`, `EnergyIntelligencePage` `32.69 kB`)
  - `npm audit`: `found 0 vulnerabilities`

## Stage 1 — Auth Cookies, CSRF & Same-Origin Proxy (`F-01`)
- `.\model\.venv\Scripts\python.exe -m pytest tests/test_stage1_auth_security.py tests/test_v1_api_postgres.py tests/test_core_journey_e2e.py -q`: **5 passed** (`15.83s`). Verified: cookie-only `X-Auth-Transport: cookie` omits `access_token` from response JSON, sets `HttpOnly`/`SameSite=Lax` + rotated CSRF token, enforces constant-time CSRF check (`403` on missing/mismatched), recovers session via `/auth/me`, blocks cross-org `403`, revokes JWT `jti` on `/auth/logout` (`401` on replay), rejects expired tokens (`401`), enforces `Secure=True` in production/HTTPS, preserves `Authorization: Bearer` compatibility.
- `frontend`: `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `npm run test -- --run` (`8 files, 24 passed in 20.68s`), `npm run build` (`4.73s`).

## Stage 2 — URL Routing, Component Decomposition & Dual-UI Docs (`F-02`, `F-13`, `F-14`)
- `frontend`: `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `npm run test -- --run` (`9 files, 27 passed in 18.26s`, adding `Router.test.ts`), `npm run build` (`4.83s`).
- Refactored `EnergyIntelligencePage.tsx` (`878->221` LOC), `LocationWeatherCard.tsx` (`545->225` LOC), `App.tsx` (`565->496` LOC), `api.ts` (`522->427` LOC), `LocationWeatherContext.tsx` (`495->405` LOC).

## Stage 3 — Network Resilience, Abort Guards & Safe Retries (`F-11`, `F-15`)
- `frontend`: `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `npm run test -- --run` (`10 files, 30 passed in 22.22s`, adding `NetworkResilience.test.tsx`), `npm run build` (`5.04s`).
- `.\model\.venv\Scripts\python.exe -m pytest tests/test_core_journey_e2e.py -q`: `1 passed in 8.09s`.
- Verified: `useWorkspaceData` uses `Promise.allSettled` (preventing secondary endpoint failures from hiding buildings), aborts stale `getReadings`/building fetches on rapid switch, handles `401` expiry safely, retries only idempotent `GET` on `502/503/504`/network error, and fixes double-fetch on initial building selection (`selectedBidRef`).

## Stage 4 — Design System & Application Shell
- `frontend`: `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `npm run test -- --run` (`10 files, 30 passed in 20.97s`), `npm run build` (`7.29s`).
- Added calm graphite/botanical design tokens (`index.css`, `tailwind.config.js`), removed heavy glassmorphism/decorative stars (`EnergixBrand.tsx`), added shared `PageHeader`/`KpiCard`/`EmptyState` primitives, and wrapped workspace in responsive `AppShell.tsx` (skip link, collapsible sidebar, mobile dialog drawer, breadcrumbs, active facility selector, connectivity pill).

## Stage 5 — Pages, WCAG 2.2 AA Accessibility & Chart Integrity (`F-03`..`F-10`, `F-12`)
- `frontend`: `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `npm run test -- --run` (`12 files, 35 passed in 28.19s`, adding `FormattingAndCharts.test.tsx` & `PagesAccessibility.test.tsx`), `npm run build` (`5.07s`), `npm audit --omit=dev` (`found 0 vulnerabilities`).
- `.\model\.venv\Scripts\python.exe -m pytest tests/test_energy_analyze_pipeline.py -q`: `3 passed in 7.34s`.

## Stage 6 — Integration Tests, CI Gates & Production Preview (`F-16`)
- **Frontend (`frontend/`):**
  - `npm run typecheck` (`tsc -b`): `0` errors
  - `npm run lint` (`eslint .`): `0` errors
  - `npm run test -- --run`: **`13 files, 37 passed in 33.20s`** (including `FullJourneyIntegration.test.tsx` verifying `credentials: "include"`, `X-Auth-Transport: cookie`, `X-CSRF-Token`, deep links, `popstate` Back/Forward, 404 alert recovery, and mobile menu `Escape`)
  - `npm run build`: clean in `5.58s` (`vendor-charts` `475.18 kB` / gzip `134.59 kB`, `vendor-react` `229.45 kB` / gzip `71.55 kB`, `index` `53.56 kB` / gzip `15.91 kB`, `EnergyIntelligencePage` `40.05 kB` / gzip `9.45 kB`, route pages lazy-split at `5.11 kB`–`17.56 kB`). Added `preview.proxy` in `frontend/vite.config.ts` for same-origin production preview testing.
- **Backend & Dashboard (`.\model\.venv\Scripts\python.exe`):**
  - Full pytest suite (`pytest -q`): **`216 passed, 1 warning in 72.02s`**
  - Streamlit dashboard suite (`pytest dashboard\tests -q`): **`36 passed in 12.59s`**
- **CI (`.github/workflows/ci.yml`):** Extended `fix/**` branch trigger, added OpenAPI path parity check (`74`), explicit `pytest -v dashboard/tests`, `npm run typecheck`, and `npm audit --omit=dev --audit-level=high`.
