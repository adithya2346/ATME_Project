# ENERGIX AI — Real-Time Upgrade Verification Evidence

Branch: `feat/realtime-forecasting`

## 1. Automated Verification Commands & Results

1. **Fresh Python 3.11 Virtual Environment (`C:\Users\deeks\AppData\Local\Temp\energix_fresh_py311`, `pip install --no-cache-dir -r requirements.txt`)**:
   - `python -m pip check`: **PASS** (`No broken requirements found` across all installed dependencies; `requirements.txt` contains 12 pinned packages).
   - `python -m pytest -v`: **126 passed, 0 failed, 0 skipped, 1 external warning** (`32.80s` runtime):
     - Member 1 pipeline tests (`model/tests/`): 27 passed
     - Member 2 & integration tests (`tests/test_api.py`, `tests/test_recommendations.py`, `tests/test_integration.py`): 39 passed
     - Member 3 dashboard tests (`dashboard/tests/test_data_access.py`, `dashboard/tests/test_realtime_dashboard.py`): 37 passed
     - Real-time, replay, leakage, concurrency, recovery, backup & security tests (`tests/test_realtime_*.py`): 23 passed
   - `python -m pytest model/tests -v`: **27 passed** (`3.64s`).
   - `git diff --check`: **PASS** (exit code 0).
   - Note on warning: `fastapi/testclient.py:1` emits upstream `StarletteDeprecationWarning` (`httpx` -> `httpx2`); zero deprecation warnings come from project source files.
2. **Member 1 Verified Artifact SHA-256 Preservation**:
   - `data/clean.csv`: `507eed43e0a938c6af58fa5bd96e5c1467feae9ad1f5d53fbdc34b97484778a2`
   - `data/forecast.csv`: `f6d510dc662b87067994918e1985ff06d165e8db690ee39bf8d39a1f08dc33ba`
   - `data/metrics.json`: `aacbe5bd0077a1ce70b3de3fb17ef2d8c3bfa034276b087e606b6675094b31d6`
   - `model/artifacts/model.txt`: CRLF working tree `172792a33308661a558ac58e4ca93126aea8a281a7ba291fa43ccacd8d0be9ac` | Git LF `159687f320a49ba4eeff142ea375daa1c6484b2dc66f77ec717b0c45df57f81c`
   - `model/artifacts/evaluation_model.txt`: CRLF working tree `2bde8cd0f2433397c747dd439546dfe436b26850eedd051a412eb85cf3b1d858` | Git LF `3e4d14b9a5656cb59d513d36811aae528cd19c1da45e80506aa8c0dad1483f22`

## 2. Full-Month December 2017 Replay (Double Run & Determinism)

Executed two independent clean runs covering the full `2017-12-01` through `2017-12-31` simulation (`744` hourly steps) with 21-day prior November warm-up using `model/artifacts/evaluation_model.txt` (`training_cutoff = 2017-12-01T23:00:00`):

- **Readings Ingested:** `3,744` total (`1,512` warm-up + `2,232` streamed hourly replay rows across 3 buildings)
- **Forecast Runs / Points Generated:** `93` runs (`31` daily `23:00` origins × `3` buildings) | `2,232` hourly predictions (`24` per run)
- **Target Dates:** `2017-12-02` through `2018-01-01` (`30` matched evaluation days = `2,160` points; `1` final incomplete future day `2018-01-01` = `72` unmatched points cleanly excluded from metrics)
- **Method Coverage:** `100.0%` LightGBM (`2,232` predictions, `0` fallback predictions)
- **Rolling Out-of-Sample Metrics (`Dec 2–31, 2017`, `2,160` matched hours):**
  - Overall: MAE `9.8451 kWh` | RMSE `14.9923 kWh` | LightGBM MAPE `9.6728%` vs Weekly Baseline MAPE `11.8868%` | Relative Error Reduction `18.63%`
  - `Hog_education_Casandra`: MAPE `2.2317%` (Baseline `2.4717%`, MAE `16.7347`, RMSE `22.7362`)
  - `Hog_education_Donnie`: MAPE `14.8332%` (Baseline `19.125%`, MAE `5.429`, RMSE `7.78`)
  - `Hog_education_Jewel`: MAPE `11.9535%` (Baseline `14.0639%`, MAE `7.3716`, RMSE `9.8408`)
- **Duration & Footprint:** `24.928s` | `1,982,464` bytes SQLite + WAL footprint
- **Determinism (`run1 == run2`):** `runs_equal = true`, `points_equal = true`, `metrics_equal = true` (identical origins, fingerprints, methods, and predictions).

## 3. Release-Gate Hardening Fixes Verified

1. **Explicit SQLite `BEGIN IMMEDIATE` write locking + atomic version assignment (`realtime/storage.py`, `realtime/inference.py`):** Fixed concurrent forced `POST /forecast/run` version collision (`UNIQUE` constraint race between `SELECT MAX(version)` and `INSERT`) and moved `PRAGMA journal_mode = WAL;` cleanly to `initialize()`.
2. **Stale Scheduler Claim Recovery (`realtime/storage.py`, `realtime/scheduler.py`):** Added TTL recovery (`stale_claim_seconds = 300`) so crashed/abandoned `'claimed'` scheduler locks are cleanly reclaimed without fabricating backdated `generated_at_utc` timestamps.
3. **WAL-safe Online SQLite Backup (`realtime/storage.py:backup_to`):** Added and tested live SQLite `.backup()` persistence & restore verification.

## 4. Full-Stack `start_app.ps1`, Disconnection & Browser Verification

- **`start_app.ps1`:** Launched Uvicorn (`8000`) + Streamlit (`8501`), verified occupied-port error handling without killing existing listeners, and confirmed clean port release (`0` orphaned listeners on termination).
- **Browser Visual & Functional Checks (`http://127.0.0.1:8501`):**
  - `HISTORICAL` Mode: Verified `MODE: HISTORICAL DATA`, `DATA SOURCE: REAL`, `METRICS: VERIFIED`, offline fallback (`DATA SOURCE: OFFLINE`) on API disconnect, and `Refresh data` reconnection to `REAL` + `VERIFIED`.
  - `SIMULATION REPLAY` Mode: Verified `48/744` progress, `Simulated UTC: 2017-12-03T05:00:00Z`, out-of-sample rolling accuracy, dark-theme card contrast fix, and reconnection state preservation.
  - `LIVE` Mode: Verified `AWAITING_DATA` (`Hog_education_Jewel`), `STALE` (`Hog_education_Donnie` at `1262.6 min` > `90 min` threshold), `READY` (`Hog_education_Casandra` with `Source: synthetic_cli_test`), and fail-closed explicit error display during API disconnection (`0` console errors, `0` Streamlit exceptions).

## 5. Known Limitations & Honest Claims

- **Physical meters:** No live ATME campus physical sub-meter feed is connected; Live ingestion tests use explicitly labelled test data (`synthetic_cli_test` / `stale_test`).
- **Model applicability:** LightGBM is trained exclusively on 3 BDG2 Hog buildings; new campus buildings require local data collection, chronological evaluation, and calibration before claiming quantitative accuracy.
- **DST days:** Live 24h day-ahead batches explicitly reject non-24-hour DST transition calendar days (`UnsupportedDSTDayError`) rather than fabricating or dropping hours.
- **Savings & tariffs:** Recommendation figures remain illustrative estimates (`₹8.00/kWh`, `0.71 kg CO₂/kWh`), flat-tariff load shifting reports `0.0 kWh` / `₹0.00`, and `18.63%` denotes forecasting error reduction rather than measured consumption savings.
