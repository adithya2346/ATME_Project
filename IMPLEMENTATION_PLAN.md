# ENERGIX AI Remediation Implementation Plan

## Priority & Scope
1. Security & data integrity (`F-01`, `F-07..F-09`)
2. Core journey E2E (`F-02`, `F-10`, `F-12`)
3. Accessibility & error handling (`F-03..F-06`, `F-11`, `F-15`)
4. Design system, refactoring & tests (`F-13`, `F-14`, `F-16`)

## Stage Breakdown
- **Stage 0 (Baseline & Safety Net):** Capture OpenAPI (74 paths), deterministic ML outputs (hourly BDG2 + 1-min UCI), Stage 0 screenshots, branch `fix/energix-v2-remediation`, and `tests/test_core_journey_e2e.py`.
- **Stage 1 (Auth & Security — F-01):**
  - Dual-compatible backend auth: support `HttpOnly` cookie (`energix_session`) + double-submit CSRF (`energix_csrf` cookie matched against `X-CSRF-Token` header on state-changing cookie requests) alongside `Authorization: Bearer` / `X-API-Key` for pytest, scripts, and Streamlit.
  - `X-Auth-Transport: cookie` omits `access_token` from JSON login/register payload so no bearer token enters browser JS memory or `localStorage`.
  - `/api/v1/auth/me` returns hydrated user profile (`id`, `email`, `full_name`, `org_id`, `role`, `csrf_token`) and ensures CSRF cookie presence.
  - Strict CORS (`allow_credentials=True` with explicit `_configured_cors_origins()` and explicit header allowlist, zero `*`), Vite same-origin proxy (`/api`, `/buildings`, `/forecast`, etc.), and Caddy/Nginx cookie/origin check.
- **Stage 2 (Routing & Structure — F-02, F-13, F-14):**
  - Zero-dependency History API URL router (`/?building=...` or `/<tab>?building=...`) handling deep links, refresh, Back/Forward, and invalid routes. Restore `EnergyIntelligencePage` job via `?job=...` without storing CSV bytes in Web Storage.
  - Split `EnergyIntelligencePage.tsx`, `App.tsx`, `LocationWeatherCard.tsx`, `api.ts`, and `LocationWeatherContext.tsx` cleanly by domain/responsibility.
  - Document React (`frontend/`) as primary UI and Streamlit (`dashboard/app.py`) as alternate hackathon/demo UI in `README.md` / architecture docs.
- **Stage 3 (Network Resilience — F-11, F-15):**
  - Switch `refreshOrgLists` to `Promise.allSettled`, propagate `AbortSignal` across building fetches, add explicit `loadingBuilding` UI states, stop polling cleanly on unmount/abort without misreporting backend cancellation, and expose clean reconnect actions.
- **Stage 4 (Design System & Shell):**
  - Graphite/botanical token system in `index.css` & `tailwind.config.js` (including chart series tokens `--chart-forecast`, `--chart-actual`, etc.), responsive collapsible sidebar, skip link, breadcrumbs, facility selector, live connectivity badge, and mobile drawer/nav.
- **Stage 5 (Pages, Accessibility & Charts — F-03..F-10, F-12):**
  - Visible `<h1>` per route, labelled forms with `aria-describedby` errors, `>=24x24px` interactive targets (`>=44x44px` coarse/mobile), collapsible data tables + CSV export + `UTC`/facility timezone + units + `MapeComparisonBar` `<1%` scale fix on charts, shared `formatMoney` keeping building/dataset currency explicit, structured UI replacing raw `<pre>` JSON dumps (developer toggle only), and full Meters table in `Buildings & Import`.
- **Stage 6 (Tests, CI & Performance — F-16):**
  - Extend Vitest + pytest coverage for cookies/CSRF/routing/race-guards/formatting/a11y, extend `.github/workflows/ci.yml` gates cleanly, and measure Vite production bundle chunks + lab CWV/TTFB/FCP/LCP.
- **Stage 7 (Verification & Re-Audit):**
  - Live Chrome + Edge visual screenshot review, full security/data-trace verification, regression compare against Stage 0 OpenAPI & ML outputs, and honest rubric re-score.
