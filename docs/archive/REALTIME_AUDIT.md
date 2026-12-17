# ENERGIX AI — Real-Time Forecasting Upgrade Audit

Generated on branch `feat/realtime-forecasting` (branched from `origin/main` at `bf3a6c8`).

## 1. Existing Architecture Summary

The verified baseline system combines three modules cleanly:

- **Member 1 (`data/`, `model/`):** Reproducible BDG2 ingestion, causal cleaning (`model/clean.py`), origin-aware lag/rolling/calendar/weather feature builder (`model/features.py`), deterministic LightGBM L1 regression training (`model/train.py`), walk-forward day-ahead inference (`model/predict.py`), metrics computation (`model/evaluate.py`), schema verification (`model/validate.py`), and static artifacts (`data/clean.csv`, `data/forecast.csv`, `data/metrics.json`, `data/source.json`, `model/artifacts/{model.txt,evaluation_model.txt,features.json,evaluation.json,training_metadata.json,quality.json,reproducibility.json}`).
- **Member 2 (`api/`, `recommend/`):** FastAPI service (`api/main.py`) serving verified historical CSV/JSON artifacts with `source.json` SHA-256 + `run_id` + `metrics_verified` validation, opt-in-only sample mode, configurable CORS (`ENERGIX_CORS_ORIGINS`), and rule-based optimization (`recommend/engine.py`, `recommend/config.py`, `recommend/savings.py`).
- **Member 3 (`dashboard/`):** Streamlit + Plotly UI (`dashboard/app.py`, `dashboard/data_access.py`) with case-insensitive header parsing, strict `metrics_verified` display gating, explicit local/sample fallbacks, and presentation docs (`docs/ARCHITECTURE.md`, `docs/DEMO_SCRIPT.md`, `docs/PITCH_OUTLINE.md`).
- **Tooling & CI:** `requirements.txt` (12 pinned packages for Python 3.11), `start_app.ps1`, `.github/workflows/ci.yml`.

## 2. Verified Baseline Checks (Phase 0)

- **Branch / PR Baseline:** PR #1 (`feat/model`), PR #2 (`integration/member1-member2`), PR #3 (`feat/dashboard`), and PR #4 (`fix/final-project-integration`, `ab1bc35`) are all `MERGED` into `origin/main` (`bf3a6c8`).
- **Test Suite:** `.\model\.venv\Scripts\python.exe -m pytest -v` -> `102 passed, 1 warning in 9.33s` (external `StarletteDeprecationWarning` in `fastapi/testclient.py:1`).
- **Verified Artifact SHA-256 Digests:**
  - `data/clean.csv`: `507eed43e0a938c6af58fa5bd96e5c1467feae9ad1f5d53fbdc34b97484778a2`
  - `data/forecast.csv`: `f6d510dc662b87067994918e1985ff06d165e8db690ee39bf8d39a1f08dc33ba`
  - `data/metrics.json`: `aacbe5bd0077a1ce70b3de3fb17ef2d8c3bfa034276b087e606b6675094b31d6`
  - `model/artifacts/model.txt`: working tree CRLF `172792a33308661a558ac58e4ca93126aea8a281a7ba291fa43ccacd8d0be9ac` | Git LF `159687f320a49ba4eeff142ea375daa1c6484b2dc66f77ec717b0c45df57f81c` (cross-platform CI accepts `{reproducibility.json, git LF}`)
  - `model/artifacts/evaluation_model.txt`: working tree CRLF `2bde8cd0f2433397c747dd439546dfe436b26850eedd051a412eb85cf3b1d858` | Git LF `3e4d14b9a5656cb59d513d36811aae528cd19c1da45e80506aa8c0dad1483f22`

## 3. Reusable Components & Model Feature Contract

### `model/features.py` & `model/predict.py`
- Ordered features (`model/artifacts/features.json`):
  `building_code`, `hour`, `weekday`, `weekend`, `month`, `fixed_holiday`, `lag_24`, `lag_48`, `lag_168`, `mean_24`, `mean_72`, `mean_168`, `temp_lag_24`.
- Building codes: `{"Hog_education_Casandra": 0, "Hog_education_Donnie": 1, "Hog_education_Jewel": 2}`.
- Holiday policy: fixed January 1 and December 25 only (`fixed_holiday`).
- Causality contract: `build_features(frame, provenance, building_codes)` requires contiguous hourly rows per building and `provenance` (`timestamp`, `building_id`, `kwh_available_at`, `temp_available_at`). Features for target timestamp `t` depend only on observations with timestamp `<= t - 24h` (`lag_24` through `mean_168`, requiring `24 + 167 = 191` hours prior to target `t`, or `192` contiguous hours up to `t`; with origin at `t_day - 1h = 23:00` prior day, `lag_24`..`mean_168` for hour `23:00` of next day look back to `23:00` of origin day and `192` hours prior).
- `predict_batch(model, targets, features, provenance, origin)` enforces `origin < targets <= origin + 24h`, computes LightGBM predictions when all features are non-null, falls back to `weekly` (`lag_168`) or `hour_median` computed strictly from `provenance <= origin`, and clips negative predictions to `0.0`.

### Training Cutoff & Model Applicability
- `model/artifacts/evaluation_model.txt` (`evaluation_train_last`: `2017-12-01T23:00:00`, 49,896 rows): genuinely out-of-sample for December 2017 replay and evaluation (`2017-12-02` through `2017-12-31`).
- `model/artifacts/model.txt` (`deployment`, trained through `2017-12-31T23:00:00`, 52,056 rows): appropriate for future/live inference (`>= 2018-01-01`), **not** for unbiased December 2017 replay accuracy measurement.
- Only the 3 trained `Hog_education_*` building codes exist in the model; new/unknown buildings without an explicit, documented proxy mapping cannot invent arbitrary LightGBM codes and must fail explicitly or use an explicit proxy/fallback policy.

### `recommend/engine.py`
- Four existing pure DataFrame rules (`_rule_night_time_waste`, `_rule_predicted_peak_demand`, `_rule_weekend_waste`, `_rule_unusual_spikes`) already enforce non-negative bounded estimates, DST fallback exclusion (`_is_dst_fallback_artifact`), spike-hour exclusion to prevent double counting, and flat-tariff zero cost savings for load shifting. Dynamic real-time/replay recommendations will reuse these functions directly.

## 4. Missing Capabilities (Target Scope)

1. Persistent SQLite database (`runtime/energix.sqlite3`) with mode isolation (`historical` / `replay` / `live`), reading revision history, immutable versioned forecast runs, scheduler state, and replay state.
2. Centralized configuration (`realtime/config.py`) + `.env.example` + constant-time `X-API-Key` authentication & request hardening (`realtime/security.py`).
3. Explicit timezone & timestamp handling (`realtime/time_utils.py`): UTC storage + per-building timezone (`US/Central` / `America/Chicago` for Hog, `Asia/Kolkata` only if explicitly configured), BDG2 naive local-standard-time convention preservation during replay, explicit DST 23h/25h day policy, and server-enforced availability semantics (`received_at`, `available_at`).
4. Validated JSON and CSV real-time ingestion (`realtime/ingestion.py`).
5. Dynamic inference wrapper (`realtime/inference.py`) around `model.features` and `model.predict` + singleton model loader + forecast versioning & input fingerprinting.
6. Day-ahead local scheduler (`23:05` run for `23:00` origin) with catch-up & duplicate run protection (`realtime/scheduler.py`).
7. Freshness & degraded-health evaluation (`READY`, `AWAITING_DATA`, `INSUFFICIENT_HISTORY`, `STALE`, `DEGRADED`, `MODEL_UNAVAILABLE`, `DATABASE_UNAVAILABLE`, `ERROR`).
8. Historical Simulation Replay engine (`realtime/replay.py`) streaming December 2017 BDG2 readings (with November 2017 warm-up) using `evaluation_model.txt`.
9. Rolling accuracy metrics (`realtime/metrics.py`) & dynamic recommendations (`realtime/recommendations.py`).
10. FastAPI real-time & replay routes (`api/realtime_routes.py`) preserving all existing Historical routes and CORS (`GET`, `POST`, `OPTIONS`).
11. Upgraded Streamlit dashboard (`dashboard/app.py`, `dashboard/data_access.py`, `dashboard/realtime_views.py`) with 3-mode switcher (`HISTORICAL`, `SIMULATION REPLAY`, `LIVE`), replay controls, dynamic accuracy/recommendations, freshness indicators, and CLI helper scripts (`scripts/replay_demo.py`, `scripts/ingest_readings.py`).

## 5. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Future data leakage in dynamic features/evaluation | Preserve `available_at <= origin` filtering; bind `evaluation_model.txt` to December 2017 replay; server assigns `received_at` on live ingestion. |
| Model artifact CRLF/LF differences on Windows vs Linux | Never rewrite `model/artifacts/*`; keep CI & integrity verification dual-hash aware without editing tracked model files. |
| Overwriting historical CSV/JSON static contracts | Keep `data/*.csv`, `data/*.json`, and existing Historical endpoints untouched; store all dynamic/replay state strictly in `runtime/energix.sqlite3`. |
| Unbounded DB growth or concurrency lock errors | SQLite WAL mode, `busy_timeout`, explicit transactions, unique constraints, and `runtime/` excluded in `.gitignore`. |
| Misrepresenting simulation or test readings as real live meters | Explicit mode badges (`HISTORICAL DATA`, `SIMULATION REPLAY`, `LIVE MODE — AWAITING METER DATA` / test-source warnings) across API & UI. |

## 6. Target File Tree

```text
ATME_Project/
├── .env.example
├── .gitignore
├── api/
│   ├── main.py (updated: lifespan, CORS methods, mount realtime router)
│   └── realtime_routes.py
├── realtime/
│   ├── __init__.py
│   ├── config.py
│   ├── schemas.py
│   ├── security.py
│   ├── time_utils.py
│   ├── storage.py
│   ├── ingestion.py
│   ├── inference.py
│   ├── scheduler.py
│   ├── replay.py
│   ├── metrics.py
│   └── recommendations.py
├── dashboard/
│   ├── app.py (updated: 3-mode view + preserved historical UI)
│   ├── data_access.py (updated: realtime/replay client methods + preserved historical client)
│   └── realtime_views.py
├── scripts/
│   ├── replay_demo.py
│   └── ingest_readings.py
├── tests/
│   ├── test_realtime_security.py
│   ├── test_realtime_storage.py
│   ├── test_realtime_time_utils.py
│   ├── test_realtime_ingestion.py
│   ├── test_realtime_inference.py
│   ├── test_realtime_scheduler.py
│   ├── test_realtime_replay.py
│   ├── test_realtime_metrics_recs.py
│   ├── test_realtime_api.py
│   └── test_realtime_integration.py
├── dashboard/tests/
│   └── test_realtime_dashboard.py
├── docs/
│   ├── REALTIME_AUDIT.md
│   ├── REALTIME_TASKS.md
│   ├── REALTIME_ARCHITECTURE.md
│   ├── REALTIME_API.md
│   └── REALTIME_VERIFICATION.md
└── runtime/ (gitignored; created at runtime)
```
