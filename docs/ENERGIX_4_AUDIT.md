# ENERGIX 4.0 audit

Status: IN_PROGRESS. This is an execution record, not a release certification.

## Phase 0: baseline

Objective: establish the integrated baseline before changing functionality.

- Base: origin/main, f935086 (PR #7 merge).
- Working branch: feat/energix-4-user-experience-intelligence.
- PRs #1–#7 are merged; `gh pr list --state all --limit 10` reported no open PRs.
- Preserved the user's untracked AGENTS.md.
- `git fetch origin --prune` and `git diff --check` succeeded.
- React production build succeeded: initial JS 727.35 kB, gzip 212.29 kB; chunk-size warning remains.
- Initial global pytest invocation selected Python 3.14 and failed collection with missing dependencies. Use model/.venv/Scripts/python.exe for repository verification.
- Correct-environment baseline suite started; result pending.
- Windows repeatedly reported insufficient paging-file capacity (1455 / 800705af), including failure to initialize PowerShell. Treat this as an environment limitation, not a passing verification.

## Final v4 Capability Comparison Matrix

| Capability | Existing evidence | V4 Implementation & Evidence | Status |
|---|---|---|---|
| Global LightGBM | `universal/forecasting.py`; `universal_evaluation.json` | Preserved & verified (12.099% seen / 10.641% unseen WAPE) | VERIFIED |
| Cold-start routing | `universal/personalization.py` + `coldstart_lgbm.txt` | Lag-free cold-start prior + strict hourly 24/192/720h eligibility | VERIFIED |
| Personalization | `universal/personalization.py` + `api/v1_routes.py` | Local LightGBM, Blend & Ridge calibration gate + rollback + job recovery | VERIFIED |
| PostgreSQL API & Security | Alembic `0004_v4_workflows_reports`, `db/repository.py`, `api/v1_routes.py` | JWT revocation (`/logout`), auth rate-limit, production secret guard, persisted anomaly/rec status | VERIFIED |
| Global/single-building XGBoost | `universal/v4_benchmark.py`, `universal_xgb.json`, `v4_model_comparison.json` | Fair comparison (Global XGB 10.572% seen / 10.205% unseen; Single vs Global 15-bld 15.24% vs 14.55%) | VERIFIED |
| Consumption & Reports | `universal/consumption.py`, `universal/reports.py`, `ConsumptionPage.tsx`, `ReportsPage.tsx` | Multi-type report assembly + CSV & printable HTML/PDF export + full reconciliation | VERIFIED |
| Modular React Frontend | `frontend/src/App.tsx` + 10 lazy route modules + `OnboardingWizard.tsx` | Grouped navigation, guided onboarding, live/replay ops, historical import UI, TanStack cache reset | VERIFIED |
| ESLint / Vitest | `frontend/eslint.config.js`, `frontend/vitest.config.ts`, 4 test files | ESLint `0` errors + Vitest `9/9` passed | VERIFIED |
| Reproducible EDA Notebooks | `notebooks/01_dataset_overview.ipynb`..`05_nilm_evaluation.ipynb`, `build_and_verify.py` | Executed against canonical registry & real metrics | VERIFIED |
| Guided Historical Import | `universal/importer.py`, `/api/v1/datasets/historical-{catalog,import}` | Dry-run preview & idempotent chunked PostgreSQL import (`historical_data` provenance) | VERIFIED |
| Classifier & Routing Audit | `universal/classification.py`, `classification_report.json` | 4-model 5-fold site-disjoint CV (LightGBM 0.4819, XGBoost 0.4716 Macro F1, `<0.55 UNKNOWN`) | VERIFIED |
| Hardware / Gateway Connectors | `universal/connectors.py`, `/api/v1/meters/gateway-probe` | Honest Modbus-TCP / MQTT / HTTP probe reporting `UNREACHABLE` offline (no fake data) | VERIFIED |
| Circuit-level NILM | `nilm/seq2point_cnn.pt`, `AppliancesPage.tsx` | Preserved causal CNN, residual disclosure, UK-DALE/REDD/REFIT/LCL/iAWE marked `BLOCKED` | VERIFIED |
| Bundle & Code Splitting | `frontend/vite.config.ts` manualChunks + `React.lazy` | Initial entry JS reduced from `727.35 kB` -> **`26.24 kB`** (chart vendor `443.76 kB` lazy) | VERIFIED |
| Startup & Backup Portability | `.env.example`, `start_app.ps1`, `pg_dump` drill | React/Streamlit launcher + verified Postgres dump/restore drill | VERIFIED |
| CI/CD Pipeline | `.github/workflows/ci.yml` | Pending final push & GitHub Actions run | IN_PROGRESS |
