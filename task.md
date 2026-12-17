# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Current Stage:** Stage 6 Complete (`F-16` VERIFIED) -> Running Stage 7 Live Browser, Security & Final Re-Audit Verification

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa` |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | Commit `90ac860` |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | VERIFIED | Commit `193e705` |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | VERIFIED | Commit `fdc7c63` |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | VERIFIED | Commit `5b41474` |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | VERIFIED | Commit `2c6fc14` |
| Stage 6 | Deep E2E tests, CI gates & bundle/perf lab check | F-16 | VERIFIED | `13/13` Vitest (`37/37`), `216` pytest, `36` Streamlit, `vite preview` proxy + CI gates |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | IN PROGRESS | Live Chrome & Edge verification against production build + PostgreSQL backend |

## Next Exact Action
Run Stage 7 live Chrome and Edge CDP end-to-end verification (real PostgreSQL backend + Vite production preview build), measure lab CWV, verify visual screenshots, compute honest re-score, and push `fix/energix-v2-remediation`.
