# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Current Stage:** Stage 5 Complete (`F-03`..`F-10`, `F-12` VERIFIED) -> Starting Stage 6 (`F-16`, CI & Performance)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa` |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | Commit `90ac860` |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | VERIFIED | Commit `193e705` |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | VERIFIED | Commit `fdc7c63` |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | VERIFIED | Commit `5b41474` |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | VERIFIED | `12/12` Vitest (`35/35`), `tsc`, `eslint`, `build` (`5.07s`) |
| Stage 6 | Deep E2E tests, CI gates & bundle/perf lab check | F-16 | IN PROGRESS | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Next Exact Action
Extend `.github/workflows/ci.yml` gates cleanly (dependency audit + OpenAPI + Streamlit explicit check), add missing frontend full-journey/navigation integration coverage (`F-16`), and commit Stage 6 before Stage 7 full browser + ML + security verification.
