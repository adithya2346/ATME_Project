# ENERGIX AI v2 Remediation Task Tracker

- **Active Branch:** `fix/energix-v2-remediation` (branched from `main` at `785ef36`)
- **Latest Stage Commit:** Pending Stage 0 commit
- **Current Stage:** Stage 0 Complete -> Starting Stage 1 (Auth Cookies + CSRF, F-01)

## Stage Statuses

| Stage | Scope | Findings Covered | Status | Verification Summary |
| :--- | :--- | :--- | :--- | :--- |
| Stage 0 | Baseline & safety net | Baseline setup | VERIFIED | Branch created, OpenAPI (74 paths) & ML baselines captured, `213` pytest + `1` E2E core smoke + `36` dashboard + `24` Vitest + `tsc` + `eslint` + `build` + `npm audit` (0) |
| Stage 1 | Auth (`HttpOnly` cookies, CSRF, Vite proxy) | F-01 | IN PROGRESS | — |
| Stage 2 | URL routing, split monoliths, dual-UI docs | F-02, F-13, F-14 | NOT STARTED | — |
| Stage 3 | Network resilience & abort/retry handling | F-11, F-15 | NOT STARTED | — |
| Stage 4 | Design tokens & app shell sidebar/topbar | Design System | NOT STARTED | — |
| Stage 5 | Pages, WCAG 2.2 AA accessibility, charts, tables | F-03..F-10, F-12 | NOT STARTED | — |
| Stage 6 | Deep E2E tests & bundle/performance lab check | F-16 | NOT STARTED | — |
| Stage 7 | Full verification, CI gate & re-audit | Release readiness | NOT STARTED | — |

## Modified Files (Stage 0)
- `tests/test_core_journey_e2e.py`
- `task.md`, `IMPLEMENTATION_PLAN.md`, `AUDIT_REMEDIATION.md`, `TEST_EVIDENCE.md`

## Known Baseline Failures / Environmental Gaps
- `pip` / `pip-audit` / `safety` not present in `model\.venv` (Python CVE audit marked BLOCKED unless tool added or CI runner checked).
- Firefox, Safari, Lighthouse, `axe-core` CLI, and screen readers (NVDA/JAWS/VoiceOver) not installed on host.

## Next Exact Action
Implement Stage 1 backend `HttpOnly` cookie session + double-submit CSRF validation + `/api/v1/auth/me` profile hydration, configure Vite same-origin proxy, and remove all `localStorage` JWT storage from `frontend/`.
