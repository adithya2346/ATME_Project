# ENERGIX AI 3.0 — Consolidated Verification Evidence

Detailed gate reports:
- **Part A Release Gate:** [PART_A_VERIFICATION.md](PART_A_VERIFICATION.md)
- **Part B (NILM) Release Gate:** [PART_B_VERIFICATION.md](PART_B_VERIFICATION.md)
- **Pre-Upgrade Audit:** [archive/ENERGIX_3_AUDIT.md](archive/ENERGIX_3_AUDIT.md)
- **Task & Phase Tracker:** [archive/ENERGIX_3_TASKS.md](archive/ENERGIX_3_TASKS.md)

## Verified Quantitative Benchmarks

1. **Preserved Original Hog Education Benchmark (`model/artifacts/`):**
   - LightGBM MAPE: `9.6728%` vs Weekly Seasonal Baseline `11.8868%` (`18.63%` relative error reduction on December 2–31, 2017 evaluation window; NOT measured energy savings).
   - Model SHA-256 checksums unchanged and enforced by CI.

2. **Part A Multi-Domain Forecasting (`universal/artifacts/universal_evaluation.json`):**
   - **Building Classifier (`universal/classification.py`):** 5-fold site-disjoint `StratifiedGroupKFold` across `1,180` BDG2 buildings (`18` sites): LightGBM `Macro F1 0.4819` (`Weighted F1 0.6133`, abstains `<0.55` to `UNKNOWN`).
   - **Universal Forecaster (`universal_lgbm.txt`):**
     - Seen Holdout (`135,682` rows, `56` buildings): WAPE `12.099%`, MASE `0.6565`, MAE `15.1756` (vs Prev-Week WAPE `18.430%`, MAE `23.1166`).
     - Unseen Zero-Shot Cohort (`82,651` rows, `16` buildings across Commercial, Education, Industrial, Residential): WAPE `10.641%`, MASE `0.6957`, MAE `7.3967` (vs Prev-Week WAPE `15.296%`, MAE `10.6325`).
   - **Industrial Forecaster (`industrial_lgbm.txt`, `36,448` industrial test rows):** WAPE `12.839%`, MAE `9.4528` (vs Global WAPE `13.374%` and Prev-Week Baseline WAPE `19.732%`).

3. **Part B High-Frequency 1-Minute Residential Circuit-Level NILM (`nilm/artifacts/nilm_evaluation.json`):**
   - Explicitly labeled **Residential Circuit-Level Estimation (UCI ID 235)** (NOT individual plug-level appliance identification).
   - Evaluated on `298,642` chronological 1-minute points from `uci_household_power_nilm` (`2010-04-24` to `2010-11-26`):
   - **Pre-conservation raw output (`seq2point_cnn_raw_pre_conservation`):** Macro MAE `70.7573 W`, Conservation Violations `32` (`0.01%` of points).
   - **Post-conservation constrained output (`seq2point_cnn`):** Macro MAE `70.7554 W`, Macro F1 `0.5335`, Energy Conservation Violations `0`, Unallocated Residual Share `0.5490` (vs Empirical Baseline Macro MAE `103.4138 W`, Macro F1 `0.5174`).
   - **Known Circuit Limitation (`laundry_submeter`):** F1 `0.1807` (recall `0.1112`) because `Sub_metering_2` mixes intermittent washer/dryer bursts (`mean ON 394.1W`) with fridge cycles (`median ON 120.0W`).
   - External datasets UK-DALE (`401`/CEDA login), MIT REDD (`Timeout`/`403`), and REFIT (`Strathclyde 403` / `Zenodo 5063428 curl 28 timeout after TLS renegotiation`) are formally marked `BLOCKED` for automated remote download; local manual REFIT archive import is supported via `nilm/refit.py` and `POST /api/v1/nilm/refit/import-local`.

4. **Final Scientific Audit Closure (Phases 1–14):**
   - **72-Facility Physical Identity Registry (`data/registry/facility_registry.json`):** Verified `72` canonical buildings = `72` unique physical facility identities (`1` UCI Household + `1` UCI Steel + `70` BDG2 buildings).
   - **Native PostgreSQL Operational Paths (`alembic 0003_part_a_realtime_pg`, `db/realtime_pg.py`):** `/realtime/*` defaults to `PostgresRealtimeStore` on PostgreSQL 16 (with `scheduler_runs` + `replay_state`); SQLite remains only in read-only legacy migrator (`db/migrate_sqlite.py`) and isolated `tmp_path` test fixtures.
   - **Actual Lovable UI/UX Integration (`https://github.com/Dhanushcs1/energix-insight-dashboard.git`):** **VERIFIED** — Imported Lovable dark botanical-emerald OKLCH design system (`#080D0B`, `#10251D`, `#168B65`, `#42BFA0`, `#E6AD58`), Geist/Geist Mono fonts, `Backdrop` grid & ambient glow, `LogoMark` SVG, sticky frosted header, and Recharts `ComposedChart` (`Area` + dashed `Line` + peak `ReferenceDot`), stripped all mock `energy-data.ts` fixtures, and wired all 11 views directly to live FastAPI + PostgreSQL `/api/v1/*` and `/api/v1/nilm/*`.
