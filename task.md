# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Latest Stage Commit:** Pending Stage 2 commit
- **Current Stage:** Stage 2 Complete (`F-02`, `F-13`, `F-14` VERIFIED) -> Starting Stage 3 (`F-11`, `F-15`)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa`: baselines + `213` pytest + `1` E2E smoke + `36` dashboard + `24` Vitest |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | Commit `90ac860`: `5/5` backend security/postgres/E2E pytest + `24/24` Vitest |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | VERIFIED | `9/9` Vitest (`27/27`), `tsc`, `eslint`, `build` (`4.83s`), `README.md` + `docs/ENERGIX_4_ARCHITECTURE.md` |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | IN PROGRESS | — |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | NOT STARTED | — |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | NOT STARTED | — |
| Stage 6 | Deep E2E tests & bundle/performance lab check | F-16 | NOT STARTED | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Next Exact Action
Implement Stage 3 network resilience (`useWorkspaceData` hook with `Promise.allSettled`, `AbortController`, retry/reconnect, safe GET retries, `ForecastPage` polling cleanup, `loadingBuilding` skeleton state, and explicit client-vs-server polling messaging).
