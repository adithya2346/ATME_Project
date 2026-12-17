# ENERGIX AI — Real-Time Forecasting & Simulation Replay Architecture

## 1. Operating Modes

ENERGIX AI operates across three cleanly separated operating modes backed by one shared ML inference & recommendation core:

1. **MODE A (`HISTORICAL`)**: Preserves static Member 1 CSV/JSON artifacts (`data/clean.csv`, `data/forecast.csv`, `data/metrics.json`, `data/source.json`), historical endpoints (`/buildings`, `/forecast`, `/metrics`, `/recommendations`, `/summary`), and offline fallback. Dashboard displays badge **`HISTORICAL DATA`**.
2. **MODE B (`SIMULATION REPLAY`)**: Streams historical December 2017 BDG2 observations from `data/clean.csv` (with a 21-day / 504h prior warm-up window) through `realtime/ingestion.py` -> SQLite (`mode='replay'`) -> `realtime/inference.py` using **`model/artifacts/evaluation_model.txt`** (trained through `2017-12-01T23:00:00`) so December 2–31, 2017 evaluation remains strictly out-of-sample. Dashboard displays **`SIMULATION REPLAY`** + exact simulated timestamp.
3. **MODE C (`LIVE`)**: Accepts authenticated (`X-API-Key`), validated hourly meter readings (`POST /readings` / `POST /readings/csv`), persists revisions in SQLite (`mode='live'`), enforces automatic `23:05` local-time scheduling for `23:00` day-ahead origins, computes dynamic LightGBM forecasts via **`model/artifacts/model.txt`**, evaluates rolling accuracy as actuals arrive, and generates dynamic recommendations. Dashboard displays **`LIVE MODE — AWAITING METER DATA`** when empty, or **`LIVE`** with explicit source and freshness state.

## 2. Module Responsibilities

- `realtime/config.py`: Validated environment configuration (`ENERGIX_DB_PATH`, `ENERGIX_API_KEY`, request/batch caps, freshness thresholds, replay speed, CORS allowlist, tariff & carbon assumptions). Never exposes secrets in `safe_summary()`.
- `realtime/security.py`: Constant-time `hmac.compare_digest` `X-API-Key` verification, explicit opt-in `ENERGIX_LOCAL_DEV_OVERRIDE`, payload size & content-type guards, identifier allowlist (`[A-Za-z0-9_.-]`), secret redaction.
- `realtime/time_utils.py`: Canonical sorted UTC ISO strings (`YYYY-MM-DDTHH:MM:SSZ`), IANA per-building timezone conversion (`zoneinfo`), BDG2 contiguous naive local-standard-time convention (`BDG2-CST` UTC-6 for replay), explicit rejection (`UnsupportedDSTDayError`) of 23h/25h DST transition days for the fixed 24h day-ahead model, and future-timestamp rejection.
- `realtime/storage.py`: Python stdlib `sqlite3` persistence (`PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`, `IMMEDIATE` write transactions, `schema_meta` versioning):
  - `buildings`: Building metadata, timezone, `model_building_code`, explicit `model_applicable` flag, `proxy_source`.
  - `readings`: Append-only revisioned observations (`UNIQUE(building_id, mode, timestamp_utc, revision)`, partial unique index `is_latest=1`) allowing exact point-in-time reconstruction (`available_at_utc <= origin_utc`) without corrupting historical origins.
  - `forecast_runs` & `forecast_points`: Immutable, versioned run metadata (`version`, `input_fingerprint`, `model_artifact`, `model_training_cutoff`, `degraded`, `trigger`, `data_as_of_utc`) and 24 hourly predictions.
  - `scheduler_runs`: Idempotent claim lock preventing duplicate forecast runs across retries or restarts.
  - `replay_state`: Persisted simulation clock, playback state, speed, and progress.
- `realtime/ingestion.py`: Atomic JSON/CSV validation with server-assigned `received_at_utc` and `available_at_utc` (clients cannot backdate availability).
- `realtime/inference.py`: Thread-safe singleton LightGBM loader (normalizing LF line endings cleanly in memory on Windows `autocrlf` checkouts), wrapping `model/features.py:build_features` and `model/predict.py:predict_batch`.
- `realtime/scheduler.py`: Daemon polling `23:05` building-local execution + 7-day missed-run catch-up.
- `realtime/replay.py`: Thread-safe `start`/`pause`/`resume`/`step`/`reset` controller.
- `realtime/metrics.py`: Building health/freshness evaluator (`READY`, `AWAITING_DATA`, `INSUFFICIENT_HISTORY`, `STALE`, `DEGRADED`, `MODEL_UNAVAILABLE`, `DATABASE_UNAVAILABLE`) + zero-safe rolling MAE/RMSE/MAPE & baseline metrics.
- `realtime/recommendations.py`: Dynamic recommendations reusing the 4 verified rules in `recommend/engine.py`.

## 3. Database Backup and Restore

Because SQLite runs in WAL mode (`runtime/energix.sqlite3`, `-wal`, `-shm`), create consistent hot backups using SQLite's online backup API rather than copying only the `.sqlite3` file while writers are active:

```powershell
python -c "import sqlite3; src=sqlite3.connect('runtime/energix.sqlite3'); dst=sqlite3.connect('runtime/energix.backup.sqlite3'); src.backup(dst); dst.close(); src.close()"
```

To restore cleanly, stop FastAPI (`Ctrl+C`), replace `runtime/energix.sqlite3` (and remove stale `-wal`/`-shm` files if present), and restart Uvicorn.
