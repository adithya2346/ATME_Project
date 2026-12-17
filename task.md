# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Latest Stage Commit:** Pending Stage 1 commit
- **Current Stage:** Stage 1 Complete (`F-01` VERIFIED) -> Starting Stage 2 (`F-02`, `F-13`, `F-14`)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa`: baselines + `213` pytest + `1` E2E smoke + `36` dashboard + `24` Vitest |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | `5/5` backend security/postgres/E2E pytest + `24/24` Vitest + `tsc` + `eslint` + `build` |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | IN PROGRESS | — |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | NOT STARTED | — |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | NOT STARTED | — |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | NOT STARTED | — |
| Stage 6 | Deep E2E tests & bundle/performance lab check | F-16 | NOT STARTED | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Modified Files (Stage 1)
- `api/v1_routes.py`, `api/main.py`, `docs/AUTH_SECURITY.md`, `tests/test_stage1_auth_security.py`
- `frontend/vite.config.ts`, `frontend/src/lib/api.ts`, `frontend/src/lib/consumption.ts`, `frontend/src/lib/session.ts`, `frontend/src/App.tsx`
- `frontend/src/lib/session.test.ts`, `frontend/src/tests/App.test.tsx`, `frontend/src/tests/Workflows.test.tsx`, `frontend/src/tests/LocationWeatherUI.test.tsx`

## Next Exact Action
Implement Stage 2: URL History API router (`F-02`) with deep links, refresh, Back/Forward, invalid-route notice, `?building=`/`?job=` restore without CSV storage; split oversized components (`F-14`); document React primary vs Streamlit demo (`F-13`).
