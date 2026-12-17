# ENERGIX AI 3.0 — Phase Tracker

Branch: `feat/energix-universal-intelligence` (from `feat/realtime-forecasting` `c411a4a`)

| Phase | Scope | Status | Verification Evidence |
|---|---|---|---|
| Phase 0 | Existing Project Audit & Branch Setup | VERIFIED | `docs/ENERGIX_3_AUDIT.md`, baseline `126 passed`, `feat/energix-universal-intelligence` created |
| Phase 1 | Remove Fake Data & Establish Provenance | VERIFIED | Deleted `dashboard/sample_data/forecast_sample.csv`, removed `SAMPLE_*` paths, added `universal/provenance.py`, `60 passed`. |
| Phase A1 | Real Dataset Research & Acquisition | VERIFIED | Acquired `uci_household_power` (2,075,259 rows), `bdg2_multisite` (1,578 buildings), `uci_steel_industry` (35,040 rows); wrote `data/registry/dataset_registry.json`. |
| Phase A2 | Unified Energy Data Preprocessing | VERIFIED | Processed 1,271,429 canonical hourly rows (72 buildings across 4 domains) + preserved 1-min Household & 15-min Steel streams; wrote `data/registry/quality_report.json`. |
| Phase A3 | Building Registry & Category ID | VERIFIED | 5-fold site-disjoint eval across 1,180 buildings (`LightGBM Macro F1 0.4819, Weighted F1 0.6133`); abstains `<0.55` to `UNKNOWN`; `building_classifier.joblib` saved. |
| Phase A4 | General-Purpose Forecasting Model | VERIFIED | Universal LightGBM (WAPE 12.10% seen / 10.64% unseen, MASE 0.6565 / 0.6957) outperforming Ridge & 3 baselines across all 4 domains. |
| Phase A5 | Personalized Forecasting Onboarding | VERIFIED | Levels 0–3 tested, chronological promotion gate (`global` vs `local`/`blend`) & rollback paths verified. |
| Phase A6 | Industrial Energy Forecasting | VERIFIED | Industrial model beats Global (-4.0% MAE) & Baseline (-34.9% MAE); 15-min Steel shift/PF analytics verified. |
| Phase A7 | Advanced Anomaly Detection | VERIFIED | Multi-method detection (negatives, gaps, stuck flatline, MAD Z-score, IsolationForest, residual) separating data faults vs operational events. |
| Phase A8 | Energy Optimization & Recommendations | VERIFIED | Domain-aware rules, flat vs TOU arbitrage, zero double-counting tested. |
| Phase A9 | PostgreSQL Migration & SQLite Migrator | VERIFIED | Live Postgres 16 container (`alembic upgrade head`, 17 tables), `pg_dump` backup (`101.5 KB`), container restart persistence, idempotent SQLite migrator (`tests/test_postgres_integration.py` PASSED). |
| Phase A10 | Secure Multi-Org FastAPI Architecture | VERIFIED | Multi-org JWT + SHA-256 scoped API keys, cross-org 403 isolation, PBKDF2 passwords, v1 CRUD/auth/jobs tested live. |
| Phase A11 | Real-Time + PostgreSQL Integration | VERIFIED | Universal forecaster, causal normalization, anomaly detection, optimization & PG persistence verified (`tests/test_v1_api_postgres.py` PASSED). |
| Phase A12 | Lovable UI/UX Frontend (`frontend/`) | VERIFIED | Integrated `Dhanushcs1/energix-insight-dashboard` dark emerald OKLCH UI, Geist fonts & Recharts `ComposedChart` (`vite build` 0 TS errors, zero mock fixtures, 11 live Postgres views). |
| Gate A | Part A Independent Release Gate | VERIFIED | `137 passed`, `docs/PART_A_VERIFICATION.md` signed off; transitioning to Part B NILM. |
| Phase B1 | NILM Dataset Acquisition | VERIFIED (UCI) / BLOCKED (UK-DALE, REDD, REFIT) | Verified `uci_household_power_nilm` (`2,075,259` 1-min rows, 3 circuits) in `data/registry/nilm_dataset_registry.json`; UK-DALE (`401`/EDC login), REDD (timeout/`403`), REFIT (`403`) honestly recorded as `BLOCKED`. |
| Phase B2 | NILM Preprocessing Pipeline | VERIFIED | `nilm/preprocessing.py`: W/kW/Wh unit normalization, `INSUFFICIENT_RESOLUTION` (`>60s`), `120`-min leakage gap split (`1.45M`/`311k`/`311k`), causal `60`-min trailing windows verified. |
| Phase B3 | NILM Identification & Disaggregation | VERIFIED | `nilm/models.py`: CPU PyTorch `CausalSeq2PointCNN` (`Macro MAE 70.76W`, `Macro F1 0.5335`, `0` violations on `298,642` test pts) vs Baseline (`103.41W`, `0.5174`). |
| Phase B4 | Appliance Energy Estimation Service | VERIFIED | `nilm/estimation.py`: non-negativity, proportional energy conservation, `unallocated_residual`, `is_measured=false` provenance, event cycles, estimates-only recommendations. |
| Phase B5 | Appliance Personalization | VERIFIED | `nilm/personalization.py`: confirmed appliance validation, residential applicability guard, holdout MAE calibration gate. |
| Phase B6 | NILM PostgreSQL & FastAPI Integration | VERIFIED | Alembic `0002_part_b_nilm` applied; `/api/v1/appliances*` & `/api/v1/nilm/*` verified (`tests/test_nilm_part_b.py`: `7 passed`). |
| Phase B7 | Appliance Intelligence Frontend Views | VERIFIED | `frontend/` `Appliance Intelligence` view built (`tsc` + `vite build`) and live Chrome DevTools verified (`INSUFFICIENT_RESOLUTION` block + `NILM ESTIMATE` flow). |
| Gate B | Part B Independent Release Gate | VERIFIED | Signed off in `docs/PART_B_VERIFICATION.md`. |
| Phase 13-16 | Docs, CI/CD, Final Audit, PR | VERIFIED | Added `facility_registry.json` (72 unique facilities), `PostgresRealtimeStore` + Alembic `0003`, personalization `/rollback`, baseload/weekend anomalies, `nilm/refit.py` local importer, RAW vs CLAMPED NILM audit, and `tests/test_scientific_audit_gates.py`. |
