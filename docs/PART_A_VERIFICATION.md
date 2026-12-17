# ENERGIX AI 3.0 — Part A Release Gate Verification

Branch: `feat/energix-universal-intelligence`
Status: **PART A GATE PASSED** (`137 passed, 0 failed, 0 skipped`; live PostgreSQL 16 + Alembic; Vite + React build green).

## 1. Datasets & Preprocessing (Phases A1–A2)

| Domain | Dataset ID | License | Scope & Volume | Sampling | Verified File |
|---|---|---|---|---|---|
| Residential | `uci_household_power` | CC BY 4.0 | 1 household (`2,075,259` 1-min raw -> `34,589` hourly canonical) | `1min` preserved + `1h` | `data/external/household_power_consumption.txt` |
| Multi-Domain | `bdg2_multisite` | CC BY-SA 4.0 | 70 high-coverage BDG2 buildings (`25` Commercial, `15` Education, `15` Industrial, `15` Residential; `1,228,080` hourly rows; `99.76%` weather coverage) + 1,180 buildings profiled for classification | `1h` | `data/raw/electricity_cleaned.csv` |
| Industrial | `uci_steel_industry` | CC BY 4.0 | 1 facility (`DAEWOO Steel`, `35,040` 15-min -> `8,760` hourly rows + reactive power/PF/`Load_Type`) | `15min` preserved + `1h` | `data/external/Steel_industry_data.csv` |

- Total canonical preprocessed cohort: **`1,271,429` hourly rows across `72` facilities** (`data/processed/canonical_hourly.csv.gz`), plus preserved high-res streams (`uci_household_1min.csv.gz`, `uci_steel_15min.csv.gz`).
- Fake sample fallbacks removed: deleted `dashboard/sample_data/forecast_sample.csv`, removed `SAMPLE_*` and `ALLOW_SAMPLE_MODE` from `api/main.py` and `dashboard/data_access.py`, added `universal/provenance.py`.

## 2. Classification, Universal Forecasting, Personalization & Industrial Results (Phases A3–A6)

- **Building Category Classification (Site-Disjoint 5-Fold `StratifiedGroupKFold` on `1,180` buildings across `18` sites):**
  - Selected **LightGBM** (`Macro F1 = 0.4819`, `Weighted F1 = 0.6133`, `Accuracy = 0.6169`, abstains `< 0.55` confidence to `UNKNOWN`) vs Random Forest (`0.4485`) and Logistic Regression (`0.3761`). Saved `universal/artifacts/building_classifier.joblib`.
- **Universal Day-Ahead LightGBM (`universal_lgbm.txt`) vs Ridge & Baselines (chronological 70/15/15 split with 192h gap + 16 unseen building-disjoint facilities):**
  - **Seen holdout (`135,682` rows, 56 facilities):** MAE `15.1756 kWh`, RMSE `56.8890`, WAPE **`12.099%`**, MASE **`0.6565`** vs Weekly Baseline (`18.430%` WAPE, `23.1166` MAE) and Ridge (`15.035%` WAPE, `18.8578` MAE).
    - By domain WAPE (Universal LightGBM vs Baseline): Residential `7.694%` vs `11.876%`; Commercial `13.583%` vs `20.470%`; Education `11.982%` vs `19.091%`; Industrial `14.309%` vs `21.127%`.
  - **Zero-shot Unseen Buildings (`82,651` rows, 16 unseen facilities across all 4 domains):** MAE `7.3967 kWh`, RMSE `14.7059`, WAPE **`10.641%`**, MASE **`0.6957`** vs Weekly Baseline (`15.296%` WAPE).
    - Unseen by domain WAPE: Residential `10.717%`, Commercial `17.532%`, Education `7.002%`, Industrial `8.136%`.
- **Industrial Facility Model (`36,448` industrial test rows):** Dedicated Industrial LightGBM MAE **`9.4528` (`12.839%` WAPE, `0.6506` MASE)** vs Universal Global `9.8474` (`13.374%` WAPE) vs Weekly Baseline `14.5287` (`19.732%` WAPE).
- **Historical Benchmark Preserved:** Original `Hog_education_*` 3-building evaluation remains untouched at `9.6728%` LightGBM MAPE vs `11.8868%` baseline (`18.63%` error reduction).

## 3. PostgreSQL, FastAPI `/api/v1` & React Frontend Verification (Phases A7–A12)

- **PostgreSQL 16 (`docker-compose.yml`):** `alembic upgrade head` created all 17 tables (`0001_initial_part_a`), verified idempotent SQLite migrator (`db/migrate_sqlite.py`), model promotion & rollback (`promote_model_version`), `pg_dump` backup (`101,590` bytes), container restart recovery, and explicit `503 PostgreSQL unavailable` when unreachable.
- **FastAPI `/api/v1`:** Verified multi-org registration/login (PBKDF2-SHA256 + HS256 JWT + org API keys), `403` cross-org isolation, Level 0 `409 AWAITING DATA`, unit-normalized ingestion, Level 2 forecasting, background personalization jobs, anomalies, and TOU vs flat recommendations.
- **React Frontend (`frontend/`):** `tsc -b && vite build` green (`6.94s`, `0` errors), Chrome DevTools verified live registration/onboarding/cold-start `409`/Datasets & Models registry against PostgreSQL (`0` JS runtime errors).
