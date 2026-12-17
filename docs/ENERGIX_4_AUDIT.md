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

## Preliminary capability comparison

| Capability | Existing evidence | Requested addition | Status |
|---|---|---|---|
| Global LightGBM | universal/forecasting.py; historical evaluation artifacts | Preserve and independently verify | VERIFIED |
| Cold-start routing | universal/personalization.py has 24/192/720 hour thresholds | Add lag-free cold-start model + eligibility enforcement | PARTIAL |
| Personalization | Existing LightGBM/blend validation and rollback | Add Ridge calibration comparison + durable DB job recovery | PARTIAL |
| PostgreSQL API | api/v1_routes.py; PostgreSQL 16 + Alembic 0003 | Harden auth/rate-limit, job recovery, anomaly workflow, reports | VERIFIED |
| Global/single-building XGBoost | xgboost==3.2.0 added to requirements.txt & venv | Fair benchmark vs LightGBM on identical chronological splits | MISSING |
| Consumption/reports | universal/consumption.py + ConsumptionPage.tsx CSV | Expand ReportsPage (daily/weekly/monthly/forecast/anomaly/NILM + PDF/CSV) | PARTIAL |
| Modular React | App.tsx still monolithic (~1,171 lines) beyond Consumption/Reports | Split into lazy pages + onboarding wizard + live/replay console | PARTIAL |
| ESLint/Vitest | ESLint 9.39.5 + Vitest 5.1.2 (7 tests pass) installed | Expand component & workflow tests across new pages | PARTIAL |
| EDA | Raw registries exist in data/registry/ | Executable reproducible notebooks (notebooks/01..05) | MISSING |
| Guided Historical Import | BDG2/UCI files on disk (`data/raw`, `data/external`) | Self-service BDG2/UCI dry-run & chunked PostgreSQL importer | MISSING |
| Classifier & Routing Audit | universal/classification.py (Macro F1 0.4819, <0.55 UNKNOWN) | Site-disjoint XGBoost vs LightGBM audit + UI abstention handling | PARTIAL |
| Hardware / Gateway Connectors | None beyond JSON/CSV API ingestion | MQTT/Modbus-TCP/HTTP adapter module failing honestly offline | MISSING |
| Circuit-level NILM | nilm/seq2point_cnn.pt verified; REFIT/UK-DALE/REDD gated | Honest REFIT/UK-DALE/REDD + London/iAWE probe & UI status | VERIFIED |
| Bundle & Code Splitting | Initial App chunk 727.35 kB JS | Reduce initial entry well below 500 kB via lazy routes | PARTIAL |
| Startup & Env Portability | start_app.ps1 (Streamlit/API) | Unified v4 startup script & complete .env.example | PARTIAL |
| CI/CD Pipeline | GitHub Actions passes Python + Postgres + Vite + Vitest/ESLint | Keep green as v4 features & notebooks are added | VERIFIED |

## Phase 0 Verification Complete
- Local `main` fast-forwarded to `origin/main` (`f935086`).
- Legacy 5 Member 1 SHA-256 checksums (`data/clean.csv`, `data/forecast.csv`, `data/metrics.json`, `model/artifacts/evaluation_model.txt`, `model/artifacts/model.txt`) verified matching `.github/workflows/ci.yml` cross-platform LF/raw expectations.
- `model/.venv` full Python suite: `189 passed, 0 failed, 0 skipped` (`40.88s`), including `39 passed` on `tests/test_{v4_data_integrity,eligibility_v4,consumption_v4}.py`.
- `frontend/`: Vitest `7/7 passed`, ESLint `0` errors.
- `xgboost==3.2.0` installed and pinned in `requirements.txt`.
