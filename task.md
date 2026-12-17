# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Current Stage:** Stage 4 Complete -> Starting Stage 5 (`F-03`..`F-10`, `F-12`)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa` |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | Commit `90ac860` |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | VERIFIED | Commit `193e705` |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | VERIFIED | Commit `fdc7c63` |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | VERIFIED | `10/10` Vitest (`30/30`), `tsc`, `eslint`, `build` (`7.29s`) |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | IN PROGRESS | — |
| Stage 6 | Deep E2E tests & bundle/performance lab check | F-16 | NOT STARTED | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Next Exact Action
Implement Stage 5 page upgrades across all 12 workspace modules (`PageHeader` `<h1>`, labelled inputs, `formatCurrency`/`formatTimestampWithZone`, `<pre>` JSON replacements with developer-only toggle, registered Meters table, chart accessibility/tables & `<1%` MAPE fix).
