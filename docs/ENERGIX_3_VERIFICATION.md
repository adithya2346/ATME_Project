# ENERGIX AI 3.0 — Consolidated Verification Evidence

Detailed gate reports:
- **Part A Release Gate:** [PART_A_VERIFICATION.md](PART_A_VERIFICATION.md)
- **Part B (NILM) Release Gate:** [PART_B_VERIFICATION.md](PART_B_VERIFICATION.md)
- **Pre-Upgrade Audit:** [ENERGIX_3_AUDIT.md](ENERGIX_3_AUDIT.md)
- **Task & Phase Tracker:** [ENERGIX_3_TASKS.md](ENERGIX_3_TASKS.md)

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

3. **Part B High-Frequency 1-Minute NILM (`nilm/artifacts/nilm_evaluation.json`):**
   - Evaluated on `298,642` chronological 1-minute points from `uci_household_power_nilm` (`2010-04-24` to `2010-11-26`):
   - `CausalSeq2PointCNN`: Macro MAE `70.7554 W`, Macro F1 `0.5335`, Energy Conservation Violations `0`, Unallocated Residual Share `0.5490` (vs Empirical Baseline Macro MAE `103.4138 W`, Macro F1 `0.5174`).
   - External datasets UK-DALE (`401`/CEDA login), MIT REDD (`Timeout`/`403`), and REFIT (`403`) were inaccessible without credentials and are formally marked `BLOCKED`.
