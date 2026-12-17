# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation`
- **Current Stage:** Stage 3 Complete (`F-11`, `F-15` VERIFIED) -> Starting Stage 4 (Design System & Shell)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Commit `8fcddfa`: baselines + `213` pytest + `1` E2E smoke + `36` dashboard + `24` Vitest |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | VERIFIED | Commit `90ac860`: `5/5` backend security/postgres/E2E pytest + `24/24` Vitest |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | VERIFIED | Commit `193e705`: `9/9` Vitest (`27/27`), `tsc`, `eslint`, `build` |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | VERIFIED | `10/10` Vitest (`30/30`), `tsc`, `eslint`, `build`, `1/1` backend E2E |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | IN PROGRESS | — |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | NOT STARTED | — |
| Stage 6 | Deep E2E tests & bundle/performance lab check | F-16 | NOT STARTED | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Next Exact Action
Implement Stage 4: Design system tokens (`index.css`, `tailwind.config.js`), calm flat surface primitives (`PageHeader`, `KpiCard`, `EmptyState`), and responsive collapsible sidebar + mobile drawer + skip link + breadcrumbs (`AppShell.tsx`).
