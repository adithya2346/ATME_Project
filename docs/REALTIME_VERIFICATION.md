# ENERGIX AI — Real-Time Upgrade Verification Evidence

Branch: `feat/realtime-forecasting` (branched from `origin/main` `bf3a6c8`).

## 1. Automated Verification Commands & Results

1. **Full pytest suite (`.\model\.venv\Scripts\python.exe -m pytest -v`)**:
   - **123 passed, 0 failed, 0 skipped, 1 external warning** (`28.15s` runtime):
     - Member 1 pipeline tests (`model/tests/`): 27 passed
     - Member 2 & integration tests (`tests/test_api.py`, `tests/test_recommendations.py`, `tests/test_integration.py`): 39 passed
     - Member 3 dashboard tests (`dashboard/tests/test_data_access.py`, `dashboard/tests/test_realtime_dashboard.py`): 37 passed
     - Real-time unit, security, storage, time, inference, replay, scheduler, API tests (`tests/test_realtime_*.py`): 20 passed
   - Note on warning: `fastapi/testclient.py:1` emits upstream `StarletteDeprecationWarning` (`httpx` -> `httpx2`); zero deprecation warnings come from project source files.
2. **Dependency compatibility (`uv pip check --python model\.venv\Scripts\python.exe`)**:
   - `Checked 52 packages in 15ms — All installed packages are compatible` (`requirements.txt` kept at 12 pinned packages; zero extra third-party dependencies introduced).
3. **Line-ending & whitespace check (`git diff --check`)**: Passed (exit code 0).
4. **Member 1 verified artifact SHA-256 preservation**:
   - `data/clean.csv`: `507eed43e0a938c6af58fa5bd96e5c1467feae9ad1f5d53fbdc34b97484778a2`
   - `data/forecast.csv`: `f6d510dc662b87067994918e1985ff06d165e8db690ee39bf8d39a1f08dc33ba`
   - `data/metrics.json`: `aacbe5bd0077a1ce70b3de3fb17ef2d8c3bfa034276b087e606b6675094b31d6`
   - `model/artifacts/model.txt`: CRLF working tree `172792a33308661a558ac58e4ca93126aea8a281a7ba291fa43ccacd8d0be9ac` | Git LF `159687f320a49ba4eeff142ea375daa1c6484b2dc66f77ec717b0c45df57f81c`
   - `model/artifacts/evaluation_model.txt`: CRLF working tree `2bde8cd0f2433397c747dd439546dfe436b26850eedd051a412eb85cf3b1d858` | Git LF `3e4d14b9a5656cb59d513d36811aae528cd19c1da45e80506aa8c0dad1483f22`

## 2. Live End-to-End Integration & Benchmark

Executed against live FastAPI (`127.0.0.1:8000`) and live Streamlit (`127.0.0.1:8501`) with `ENERGIX_DB_PATH=runtime/live_e2e_test.sqlite3`:

- **Simulation Replay 72h benchmark (`scripts/replay_demo.py --steps 72 --reset`)**:
  - Completed 21-day warm-up + 72 hourly steps + 9 dynamic forecast runs (all 3 Hog buildings × 3 origins) + SQLite persistence + rolling evaluation in **2.65s**.
  - Rolling Out-of-Sample Accuracy (144 evaluated hours Dec 2–3, 2017, `evaluation_model.txt`):
    - LightGBM MAE: `9.7156 kWh` | RMSE: `12.3243 kWh` | MAPE: `10.8676%` | Weekly Baseline MAPE: `12.4191%`.
- **Live JSON ingestion benchmark (`scripts/ingest_readings.py --hours 240`)**:
  - Inserted 240 explicit test readings via HTTP `POST /readings` with `X-API-Key` in **0.31s**.
- **SQLite DB footprint**: `860,160 bytes` (~`0.84 MB`).
- **Chrome DevTools Visual Verification (`http://127.0.0.1:8501`)**:
  - Scenario A (`HISTORICAL` mode): Verified `MODE: HISTORICAL DATA`, `DATA SOURCE: REAL`, `METRICS: VERIFIED`, Jan 1 2018 KPIs (`17,531 kWh`, peak `762 kWh` at `14:00`), LightGBM `9.67%` vs Baseline `11.89%` (`18.63%` error reduction), zero console/UI errors.
  - Scenario B (`SIMULATION REPLAY` mode): Verified `SIMULATION REPLAY`, `Simulated UTC: 2017-12-04T05:00:00Z`, `Playback: PAUSED`, `Health: READY`, progress bar (`72/744`), recent & forecast charts, rolling accuracy card, and dark-theme CSS contrast fix on `.exai-card` (`#374151` text on `#ffffff` background).
  - Scenario C (`LIVE` mode): Verified `LIVE`, `Health: READY`, `Building: READY`, `Source: synthetic_cli_test`, 240h ingested chart, zero UI errors.
  - Console errors: `0` | Failed network requests: `0` (`162/162` HTTP `200`/`304`).

## 3. Known Limitations & Honest Claims

- **Physical meters:** No live ATME campus physical sub-meter feed is wired yet; Live mode ingests API/CSV telemetry and clearly flags synthetic CLI test feeds (`synthetic_cli_test`).
- **Model applicability:** LightGBM was trained on 3 BDG2 Hog buildings; new campus buildings without validated local retraining require explicit model retraining/calibration before claiming quantitative accuracy.
- **DST days:** Live 24h day-ahead batches explicitly reject non-24-hour DST transition calendar days (`UnsupportedDSTDayError`) rather than fabricating or dropping hours.
- **Savings & tariffs:** Recommendation figures remain illustrative estimates (`₹8.00/kWh`, `0.71 kg CO₂/kWh`), flat-tariff load shifting reports `0.0 kWh` / `₹0.00`, and `18.63%` denotes forecasting error reduction rather than measured consumption savings.
