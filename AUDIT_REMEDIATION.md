# Audit Remediation Ledger (F-01 to F-16)

| ID | Severity | Area | Status | Planned Stage | Remediation Summary & Verification Notes |
| :--- | :--- | :--- | :--- | :---: | :--- |
| F-01 | HIGH | Bearer JWT in `localStorage` | VERIFIED | Stage 1 | Migrated browser auth to `HttpOnly` `energix_session` cookie + rotated `energix_csrf` double-submit CSRF + Vite same-origin proxy + strict CORS (`allow_credentials=True`, explicit origin/header allowlists); scrubbed legacy `localStorage` credentials. Verified by `test_stage1_auth_security.py`, `App.test.tsx`, `session.test.ts` |
| F-02 | HIGH | State-only tab navigation | VERIFIED | Stage 2 | History API `/app/<page>` + `?building=` / `?job=` URL routing (`router.ts`, `navigation.tsx`), `popstate` Back/Forward sync, deep-link restore, and explicit 404 invalid-route alert |
| F-03 | HIGH | Missing `<h1>` on 9/10 pages | NOT STARTED | Stage 5 | Add visible page-level `<h1>` + heading hierarchy on every view |
| F-04 | HIGH | Unlabeled form controls | NOT STARTED | Stage 5 | Add explicit `<label>` / `aria-label` + error `aria-describedby` on all Auth, Buildings, Meters, Appliances, Settings inputs |
| F-05 | HIGH | Chart keyboard / table accessibility | NOT STARTED | Stage 5 | Add `role="img"`, `aria-label`, toggleable HTML data table, and CSV download to all Recharts charts |
| F-06 | MEDIUM | Touch targets `<24px` at `320px` & `<44px` mobile | NOT STARTED | Stage 5 | Enforce `min-h-6 min-w-6` desktop / `min-h-11` mobile tap targets across buttons/pills |
| F-07 | MEDIUM | Currency & Indian formatting inconsistency | NOT STARTED | Stage 5 | Shared `formatCurrency` helper preserving each building/dataset currency cleanly (`en-IN` grouping for INR) |
| F-08 | MEDIUM | Missing chart units, UTC labels & hardcoded colors | NOT STARTED | Stage 5 | Add explicit `kWh` / `%` axis labels, `(UTC)` + facility local time labels, and CSS variable tokens |
| F-09 | MEDIUM | Chart peak labeling & MAPE `<1%` clamp | NOT STARTED | Stage 5 | Label recorded vs forecast peak markers and normalize `MapeComparisonBar` by `Math.max(max, 1e-6)` |
| F-10 | MEDIUM | Raw `<pre>` JSON dumps in operational views | NOT STARTED | Stage 5 | Replace raw JSON blocks in Insights, Appliances, Reports, Live Replay with structured KPI cards/tables + collapsible developer JSON toggle |
| F-11 | MEDIUM | `Promise.all` fail-fast & uncancelled fetches | VERIFIED | Stage 3 | Moved org lists to `Promise.allSettled` (`useWorkspaceData`), wired `AbortController` + safe GET retry (`apiCore`), unmount polling cleanup (`ForecastPage`), and `Stop Waiting (Server Continues)` controls |
| F-12 | MEDIUM | Registered `meters` array not displayed | NOT STARTED | Stage 5 | Render full registered Meters table (`meter_id`, interval, unit, method) in `Buildings & Import` |
| F-13 | LOW | React vs Streamlit roles undocumented | VERIFIED | Stage 2 | Documented React primary platform UI (`frontend/`) vs Member 3 alternate Streamlit demo (`dashboard/app.py`) in `README.md` & `docs/ENERGIX_4_ARCHITECTURE.md` |
| F-14 | LOW | Monolith components (`>300` LOC) | VERIFIED | Stage 2 | Decomposed `EnergyIntelligencePage` (`878->221` LOC), `LocationWeatherCard` (`545->225` LOC), `App` (`AuthScreen`, `RootErrorBoundary`, `navigation`, `router`), `apiCore`, `locationWeatherHelpers` |
| F-15 | LOW | Missing building-switch loading state | VERIFIED | Stage 3 | Added explicit `loadingBuilding` live status indicator during facility switches alongside `buildingReqSeq` + `AbortController` race cancellation |
| F-16 | LOW | Shallow / over-mocked tests | NOT STARTED | Stage 6 | Add Vitest label/keyboard/routing/race tests, cookie/CSRF pytest security tests, and real live-backend E2E suite |
