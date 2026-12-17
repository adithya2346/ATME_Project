# AI-based energy consumption forecasting and optimization (ENERGIX AI)

Complete integrated **Member 1 (Data + LightGBM Forecasting)**, **Member 2 (FastAPI Backend + Recommendation Engine)**, and **Member 3 (Streamlit Dashboard + Pitch)** platform for our three-person campus-energy hackathon.

- **Implementation status:** All three modules (`data/` + `model/`, `api/` + `recommend/`, `dashboard/` + `docs/`) are implemented, integrated, and verified end-to-end.
- **Dataset:** Building Data Genome Project 2 (BDG2) — cleaned electricity (`2016–2017`, `52,632` hourly observations), site `Hog` (`US/Central`), three educational buildings (`Hog_education_Casandra`, `Hog_education_Donnie`, `Hog_education_Jewel`). **This is historical external-site data, not live ATME campus meter data.**
- **Forecast & evaluation dates:** Evaluation covers **December 2–31, 2017** (`720` hours/building). Forecast origin is **2017-12-31 23:00 local standard time**; the next 24-hour forecast window is **January 1, 2018**, not today's date.
- **Forecasting accuracy:** LightGBM MAPE **9.673%** vs weekly seasonal baseline **11.887%** — a relative forecasting error reduction of **18.63%**. Forecasts alone do **not** prove measured electricity consumption savings.

## Setup and execution

Python **3.11** is required. On a fresh clone, the backend and dashboard run directly from the committed verified artifacts in `data/` without re-downloading the raw BDG2 dataset. On Windows:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
python -m pytest -v
```

### One-command full-stack launch (Windows)

```powershell
.\start_app.ps1
```

This verifies Python 3.11 and required dependencies, checks that ports `8000` and `8501` are free without killing unrelated processes, starts FastAPI, waits for backend readiness, launches Streamlit, and cleanly shuts down both processes on exit (`Ctrl+C`).

### Individual startup commands

1. **FastAPI backend** (`http://127.0.0.1:8000`, Swagger UI at `http://127.0.0.1:8000/docs`):
   ```powershell
   python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```
2. **Streamlit dashboard** (`http://127.0.0.1:8501`):
   ```powershell
   python -m streamlit run dashboard/app.py --server.port 8501
   ```
3. **Optional Member 1 pipeline regeneration** (uses cached `data/raw/` when present or downloads BDG2 when absent):
   ```powershell
   python -m model.run
   python -m pytest model/tests -v
   ```

If using `uv`:

```powershell
uv venv --python 3.11 model/.venv
uv pip install --python model/.venv/Scripts/python.exe -r requirements.txt
uv pip check --python model/.venv/Scripts/python.exe
.\model\.venv\Scripts\python.exe -m pytest -v
.\start_app.ps1
```

On Linux/macOS use `python3.11 -m venv .venv` and `source .venv/bin/activate`.
Run commands from the repository root. The integrated stack uses NumPy, pandas, SciPy, CPU LightGBM, FastAPI, Uvicorn, Pydantic, httpx, Streamlit, Plotly, Requests, and pytest. No GPU, paid API, or external database is required.

## Ownership, architecture and directory structure

Member 1 owns only `data/`, `model/`, `README.md`, and `requirements.txt`.
The API/recommendation engine belongs to Member 2; the dashboard/pitch belongs to Member 3.

```mermaid
flowchart LR
    A[BDG2 or labelled synthetic data] --> B[Hourly cleaning and provenance]
    B --> C[Past-only features]
    C --> D[Train and validation selection]
    D --> E[Frozen daily test forecasts]
    E --> F[Fair metrics vs weekly baseline]
    E --> G[Separate deployment refit]
    G --> H[24 future hours per building]
    F --> I[Validated integration files]
    H --> I
    I --> J[Member 2 FastAPI + Recommendations]
    J --> K[Member 3 Streamlit Dashboard]
```

```text
.github/workflows/ci.yml       Python 3.11 CI: pip check, contracts, SHA-256, pytest
start_app.ps1                  one-command Windows startup for FastAPI + Streamlit
api/
  main.py                      FastAPI app, strict source/SHA-256/run_id checks, CORS, endpoints
dashboard/
  app.py                       Streamlit + Plotly single-screen dashboard
  data_access.py               case-insensitive API client, header verification, offline fallback
  sample_data/                 labelled offline sample fixtures
  tests/                       dashboard data-access and header verification tests
docs/
  ARCHITECTURE.md              system and sequence diagrams
  DEMO_SCRIPT.md               2-minute live hackathon demo script
  PITCH_OUTLINE.md             5-slide hackathon pitch outline
recommend/
  config.py                    configurable illustrative tariff, CO2 factor, and rule thresholds
  engine.py                    4 explainable rules, DST-artifact guard, non-overlapping bounds
  rules.py                     public rules interface re-exporting engine rules
  savings.py                   validated energy, INR cost, and CO2 calculation helpers
tests/
  test_api.py                  API endpoint unit tests
  test_recommendations.py      recommendation rule and savings unit tests
  test_integration.py          end-to-end Member 1 + Member 2 integration and security tests
data/
  get_data.py                  acquisition, caching, source validation and synthetic generation
  raw/                         ignored original downloads and selected source CSVs
  clean.csv                    cleaned hourly observations
  forecast.csv                 frozen test predictions plus future predictions
  metrics.json                 two measured MAPE percentages
  source.json                  authenticity, status, forecast origin and checksums
  quality_report.md            source, quality statistics, policies and limitations
model/
  config.py                    constants and atomic writes
  clean.py                     cleaning, provenance, outlier flags and chronological splits
  features.py                  target-relative lags and origin-aware rolling means
  train.py                     validation selection and separate deployment refit
  evaluate.py                  comparable MAPE, MAE and RMSE
  predict.py                   daily batches and fallback chain
  validate.py                  exact integration contract checks
  run.py                       one-command pipeline and staged publication
  sample.py                    explicitly unverified initial integration fixtures
  tests/                       unit, leakage, forecast, schema and integration tests
  artifacts/
    evaluation.json            detailed overall and building-level metrics
    evaluation_model.txt       frozen pre-test model
    model.txt                  deployment model fitted on all eligible history
    features.json              ordered features, building encoding and availability rules
    training_metadata.json     split boundaries, selection evidence, parameters, versions and timing
    data_provenance.csv         original actuals, imputation states and availability times
    test_predictions.csv       frozen test predictions, baselines, methods and origins
    future_predictions.csv     deployment predictions and fallback diagnostics
    quality.json               machine-readable quality findings
  PLAN.md                      decisions and phase verification ledger
```

## Dataset, attribution and acquisition modes

Source: [Building Data Genome Project 2](https://github.com/buds-lab/building-data-genome-project-2).
Attribution: Miller, C., Kathirgamanathan, A., Picchetti, B. et al., *The Building Data Genome
Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition*,
Scientific Data 7, 368 (2020), [doi:10.1038/s41597-020-00712-x](https://doi.org/10.1038/s41597-020-00712-x).
The repository [LICENSE](https://github.com/buds-lab/building-data-genome-project-2/blob/master/LICENSE)
is titled “Attribution-ShareAlike 4.0 Unported”; preserve attribution and its share-alike terms
when redistributing derived data. This describes the dataset, not a new code license.

Official inputs are `data/meters/cleaned/electricity_cleaned.csv`, `data/weather/weather.csv`
and `data/metadata/metadata.csv`. Git LFS media URLs retrieve actual files; pointer files,
malformed CSVs and unreasonable sizes are rejected. Downloads are cached and SHA-256 hashes
record the exact bytes used. URLs follow `master`; retain the cache to reproduce this dataset version.

Education buildings require at least 90% valid meter coverage and corresponding weather.
Same-site trios are ranked by meter coverage, with lexical ties, without using model accuracy.

| Building | Site | Primary usage | Hours | Missing electricity |
|---|---|---|---:|---:|
| Hog_education_Casandra | Hog | Education | 17,544 | 0 (0%) |
| Hog_education_Donnie | Hog | Education | 17,544 | 0 (0%) |
| Hog_education_Jewel | Hog | Education | 17,544 | 0 (0%) |

Total: **52,632** observations, **2016-01-01 through 2017-12-31**. Observed weather coverage is
**99.9772%**. Short weather gaps are causally filled. The selected electricity series have no
missing/invalid readings, duplicates or newly flagged outliers; synthetic tests exercise these cases.

```powershell
python -m model.run --source auto
python -m model.run --source real
python -m model.run --source synthetic
python -m model.run --source auto --deadline-seconds 900
python -m model.run --source synthetic --output-root model/synthetic_run
```

- `auto`: attempt real data, then explicitly print and record any synthetic fallback reason.
- `real`: fail clearly if download, validation or eligibility fails; never silently substitute data.
- `synthetic`: seed 42; 365 days for three simulated education buildings, with daily/weekly/seasonal
  patterns, cooling, noise, peaks, and short/long missing intervals. Not measured campus consumption.
- `sample`: initial fixtures only, with **unverified placeholder metrics**.

The acquisition deadline defaults to 15 minutes, with bounded request/read timeouts and at most
two attempts per file. Cached data are validated on reuse. Tests use temporary output roots.
`python -m model.sample` deliberately replaces integration files with sample fixtures; use it only
when you intend to reset completed outputs to sample mode.

## Preprocessing and forecast-origin availability

The official [meter documentation](https://github.com/buds-lab/building-data-genome-project-2/wiki/Meters-data-features)
specifies hourly kWh; [weather documentation](https://github.com/buds-lab/building-data-genome-project-2/wiki/Weather-features)
specifies Celsius and local time with DST ignored. No Kaggle-unit conversion is used.
Outputs retain naive ISO 8601 local standard time for the US/Central site, without UTC suffixes
or DST insertion/removal. Do not reinterpret them as UTC or India local time.

Duplicate timestamp/entity rows keep the first input observation. Buildings share a complete
hourly timeline; weather joins use site and timestamp. Negative/nonfinite consumption is invalid.
Closed gaps up to three hours use the preceding observed value; long, leading and trailing gaps
remain empty. There is no backward fill, interpolation or centered window.

Provenance keeps original `actual_kwh`, `state` (`observed`, `missing`, `invalid`), `imputed`,
`outlier`, `kwh_available_at`, and `temp_available_at`. A short gap's length is known only when
readings resume: its filled values are unavailable to forecasts before that closing timestamp.
The closing reading's value is not used for filling. Missing original observations never become
training labels or evaluation ground truth. Training-only 3-IQR thresholds flag readings;
this module does not remove consumption peaks.

Features: deterministic categorical building code; hour, weekday, weekend, month; fixed January 1
and December 25 indicators; consumption lags 24/48/168 hours; rolling means over 24/72/168 hours
shifted by 24 hours; and temperature lagged 24 hours. The fixed holiday indicator is **not** a
validated national or campus calendar. Rolling means ignore unavailable values, returning NaN
when empty; LightGBM handles missing features natively. Supervised training has a 192-hour warmup.

Each daily batch originates at 23:00 on the previous day. Consumption/weather features must be
timestamped at most target-minus-24-hours **and** available by that shared origin. Features are
isolated by building; inputs must be hourly. Target-hour observed weather is never used.

## Chronological training, evaluation and fallback

| Period | Inclusive local-standard-time range |
|---|---|
| Training | 2016-01-01 00:00 — 2017-11-01 23:00 |
| Validation | 2017-11-02 00:00 — 2017-12-01 23:00 |
| Untouched test | 2017-12-02 00:00 — 2017-12-31 23:00 |
| Future | 2018-01-01 00:00 — 2018-01-01 23:00 |

One global CPU LightGBM model uses seed 42 and two threads. Two candidates (15/31 leaves,
learning rate 0.05, up to 500 rounds) use validation-only early stopping with 30-round patience.
Validation MAE selected **31 leaves and 256 rounds**. Parameters are frozen, then the evaluation
model is refitted on train+validation and kept fixed for all 30 daily test origins.
Observed test history becomes available to subsequent origins without updating weights.
Only after evaluation is a separate deployment model refitted on all eligible observed history.

The weekly seasonal baseline uses consumption at `t - 168 hours`, separately per building.
Missing baseline values stay missing, not zero; causally imputed history usage is counted.
Both models use identical eligible observed rows. MAE/RMSE include observed zeros; MAPE additionally
excludes zeros and is expressed as a percentage. No eligible nonzero actuals means unsuccessful
evaluation, not a fabricated metric. Detailed output includes exclusions, coverage, fallbacks,
raw LightGBM and operational metrics, overall and per building.

Prediction fallback: LightGBM → weekly lag → building/hour median of observed history available
at the origin. If all fail, validation fails. Negative predictions are clipped and counted;
nonfinite predictions fall back. Test accuracy never triggers a switch to the baseline.

### Actual measured results

| Metric | LightGBM pipeline | Weekly baseline |
|---|---:|---:|
| MAPE (%) | 9.6728 | 11.8868 |
| MAE (kWh) | 9.8451 | 11.2666 |
| RMSE (kWh) | 14.9923 | 18.7933 |
| Prediction coverage (%) | 100 | 100 |

| Building | Model MAPE (%) | Baseline MAPE (%) | Model MAE | Baseline MAE | Model RMSE | Baseline RMSE |
|---|---:|---:|---:|---:|---:|---:|
| Hog_education_Casandra | 2.2317 | 2.4717 | 16.7347 | 18.5290 | 22.7362 | 27.9094 |
| Hog_education_Donnie | 14.8332 | 19.1250 | 5.4290 | 6.8442 | 7.7800 | 10.9797 |
| Hog_education_Jewel | 11.9535 | 14.0639 | 7.3716 | 8.4264 | 9.8408 | 12.6519 |

All **2,160** test rows were eligible, with no exclusions, fallbacks or clips. The model beat the
baseline overall and for each building in this period. Raw and operational metrics match.
The initial cached real-data run took **11.9 seconds**, excluding downloads and environment setup.
Current timing/version evidence is in `source.json` and `training_metadata.json`.

## Team integration, API reference & recommendation methodology

### Data contracts (`data/`)

Consume these four files, retaining exact schemas and treating empty CSV fields as missing:

```csv
timestamp,building_id,kwh,temp_c
```

`clean.csv`: historical hourly consumption and temperature (`52,632` rows, sorted by building then timestamp).

```csv
timestamp,building_id,actual_kwh,predicted_kwh
2017-12-02T00:00:00,Hog_education_Casandra,740.9680000000003,739.5236877736633
2018-01-01T00:00:00,Hog_education_Casandra,,720.7565564641664
```

`forecast.csv`: **2,232 rows = 720 test + 24 future hours per building**. Future `actual_kwh` values are empty (`null` in API JSON). Select future rows using `timestamp > source.forecast_origin` (`2017-12-31T23:00:00`), never null `actual_kwh` alone.

```json
{"mape": 9.67279481420204, "baseline_mape": 11.88684802549154}
```

`metrics.json`: exact two-key percentage contract. Full metrics are in `model/artifacts/evaluation.json`.
`source.json` records `mode`, `training_status`, `metrics_verified`, `building_ids`, `forecast_origin`, `run_id`, and `output_sha256`.

### FastAPI backend endpoints (`api/main.py`, port `8000`)

All data endpoints enforce `training_status == "completed"`, `metrics_verified == true`, valid `output_sha256` checksums, and consistent `run_id` reads. Implicit sample fallback is disabled; missing or corrupted data returns `500`/`503` (use `ENERGIX_ALLOW_SAMPLE=true` only when deliberately running without `data/`).

CORS defaults strictly to local development origins (`http://localhost:8501`, `http://127.0.0.1:8501`, `http://localhost:3000`, `http://127.0.0.1:3000`). Override via comma-separated `ENERGIX_CORS_ORIGINS` before public deployment and never use `*` in production.

- `GET /` — service health status (`{"project": "ENERGIX AI", "role": "API + Recommendations", "status": "running"}`).
- `GET /buildings` — returns the verified building list object:
  ```json
  {
    "buildings": [
      "Hog_education_Casandra",
      "Hog_education_Donnie",
      "Hog_education_Jewel"
    ],
    "data_source": "real"
  }
  ```
- `GET /forecast?building_id=Hog_education_Casandra` — returns `744` hourly points (`720` Dec 2017 test rows + `24` Jan 1, 2018 future rows with `"actual_kwh": null`):
  ```json
  [
    {"timestamp": "2017-12-02T00:00:00", "actual_kwh": 740.9680000000003, "predicted_kwh": 739.5236877736633},
    {"timestamp": "2018-01-01T00:00:00", "actual_kwh": null, "predicted_kwh": 720.7565564641664}
  ]
  ```
- `GET /summary` (optional `building_id`) — summarizes the authoritative future 24-hour window (`2018-01-01`) derived strictly from `timestamp > forecast_origin`:
  ```json
  [
    {
      "forecast_date": "2018-01-01",
      "building_id": "Hog_education_Casandra",
      "daily_predicted_kwh": 17531.1,
      "peak_hourly_kwh": 762.43,
      "peak_timestamp": "2018-01-01T14:00:00",
      "average_hourly_kwh": 730.46,
      "data_source": "real"
    }
  ]
  ```
- `GET /metrics` — returns `metrics.json` plus `X-Metrics-Verified`, `X-Data-Mode`, and `X-Training-Status` headers:
  ```json
  {"mape": 9.67279481420204, "baseline_mape": 11.88684802549154}
  ```
- `GET /recommendations?building_id=Hog_education_Casandra` — returns explainable rules (`title`, `reason`, `saving_kwh`, `saving_inr`). Interactive OpenAPI docs are at `/docs` and `/openapi.json`.

### Recommendation methodology & illustrative assumptions (`recommend/`)

1. **Night-time base load (`22:00–05:59`):** triggers when night mean exceeds `65%` of daytime median (`45%` target ratio, `50%` capture factor).
2. **Predicted peak demand:** evaluates only `timestamp > forecast_origin` (`2018-01-01`) against `1.25x` historical median. Because shifting load in time under a flat tariff does not reduce net energy use, load-shifting recommendations report `saving_kwh: 0.0` and `saving_inr: 0.0`.
3. **Weekend waste:** triggers when weekend mean exceeds `85%` of weekday mean (`50%` target ratio, `40%` capture factor), excluding night hours (`22:00–05:59`) so savings never double-count with Rule 1.
4. **Unusual spikes:** modified Z-score (`MAD > 3.5`) and rolling-median (`> 1.75x`, `50%` capture). US DST-fallback aggregation double-hours (e.g., `2017-11-05 02:00` at ~2x neighbors) are excluded as meter artifacts rather than billed as waste; genuine spike timestamps are excluded from night/weekend savings to prevent double-counting.

**Illustrative tariff & emissions assumptions:** `recommend/config.py` uses `ELECTRICITY_TARIFF_INR_PER_KWH = 8.0` INR/kWh and `CO2_EMISSION_FACTOR_KG_PER_KWH = 0.71` kg CO2/kWh (India CEA grid average reference). Because the BDG2 buildings are at a US site (`Hog`, `US/Central`) with no tariff metadata, both constants are configurable illustrative Indian campus assumptions—not measured site rates. Recommendation totals span the 731-day historical window (`2016-01-01`–`2017-12-31`), with daily, monthly, and CO2 equivalents labelled explicitly in `reason`.

### Dashboard offline behavior & hackathon demonstration

- **Live API mode:** `dashboard/app.py` connects to `http://127.0.0.1:8000` (override with `ENERGIX_API_BASE_URL`), renders **DATA SOURCE: REAL** and **METRICS: VERIFIED** badges, plots historical vs predicted (`Dec 2–31, 2017`) and next-24-hour (`Jan 1, 2018`) hourly bars with peak-hour highlights, displays Model Performance (`9.67%` vs `11.89%`, `18.63%` error reduction), and renders per-building recommendation cards.
- **Offline fallback:** If port `8000` is unreachable, `dashboard/data_access.py` falls back gracefully to verified local artifacts in `data/` (**DATA SOURCE: OFFLINE**) and displays a clear offline banner while hiding backend-only recommendations; only if no local dataset exists does it fall back to `dashboard/sample_data/` (**SAMPLE**).
- **Demo preparation:** Follow [docs/DEMO_SCRIPT.md](file:///c:/Users/deeks/Downloads/ATME_Project/docs/DEMO_SCRIPT.md), [docs/PITCH_OUTLINE.md](file:///c:/Users/deeks/Downloads/ATME_Project/docs/PITCH_OUTLINE.md), and [docs/ARCHITECTURE.md](file:///c:/Users/deeks/Downloads/ATME_Project/docs/ARCHITECTURE.md). Start with `.\start_app.ps1`, open `http://127.0.0.1:8501`, confirm **REAL** + **VERIFIED** badges, switch buildings in the sidebar, and state clearly that `18.63%` is forecasting error reduction and `2018-01-01` is the dataset's forecast horizon.

## Tests and troubleshooting

```powershell
python -m pytest -v
python -m pytest model/tests -v
```

The test suite verifies **126** automated tests across all modules: Member 1 acquisition/cleaning/leakage/forecasting/schemas (`27` tests), Member 2 recommendation rules/savings/API (`27` tests), Member 3 dashboard data-access/UI (`37` tests), original end-to-end integration/security/live-Uvicorn tests (`12` tests), and real-time ingestion/storage/timezone/inference/scheduler/replay/API/release-gate tests (`23` tests). See `model/PLAN.md` for Member 1's phase ledger.

*Note on pytest warnings:* `starlette.testclient` (`starlette==1.10.0` via `fastapi==0.168.1`) emits one upstream `StarletteDeprecationWarning` requesting `httpx2` when importing `TestClient` with `httpx==0.29.0`; zero deprecation warnings originate from project source code.

- **Wrong interpreter:** activate Python 3.11 or use `model/.venv/Scripts/python.exe` directly.
- **No pip in a uv environment:** use the `uv pip install` command above, or create a conventional venv.
- **Captive portal/certificate errors:** authenticate your network in a browser and retry. Do not
  disable certificate verification. This build's initial network issue was resolved by login.
- **Real acquisition fails:** inspect the printed error; explicit synthetic mode works offline.
- **Stale lock after a killed process:** first verify no pipeline is running, then remove only
  `model/artifacts/.run.lock` and retry. Ordinary exceptions release it automatically.
- **Excel locks a file:** close it before publication; otherwise the run fails and marks results unverified.
- **Too little history:** require at least 90 complete aligned days; do not use random splits.

## Limitations and future improvements

The cleaned BDG2 release already removes some outliers/zeros retrospectively. Results are conditional
on that published release, not proof of causal upstream sensor processing or accuracy on raw campus
meters. This module's own feature, imputation and split logic is tested for availability leakage.

Data are old and from another site. There is no live weather forecast, occupancy schedule, equipment
state, floor-area feature, verified local holiday calendar, uncertainty interval or production monitoring.
Errors differ substantially by building; percentage errors are sensitive to small loads. Next steps:
validate raw local-campus data, use origin-available weather forecasts and local calendars, evaluate
more seasons, and measure savings independently before making reduction claims.

## Real-time ingestion & simulation replay upgrade

The platform now supports three isolated operating modes backed by SQLite WAL persistence (`runtime/energix.sqlite3`, gitignored) and the verified Member 1 LightGBM artifacts without altering any historical CSV/JSON results:

1. **HISTORICAL (`HISTORICAL DATA`):** Serves the verified `2016–2017` BDG2 benchmark and `2018-01-01` forecast from static `data/` artifacts.
2. **SIMULATION REPLAY (`SIMULATION REPLAY`):** Streams December 2017 BDG2 readings (with a 21-day warm-up) using `model/artifacts/evaluation_model.txt` (`training_cutoff = 2017-12-01`) for strictly out-of-sample dynamic rolling evaluation.
3. **LIVE (`LIVE` / `LIVE MODE — AWAITING METER DATA`):** Authenticated (`X-API-Key`) hourly JSON/CSV ingestion (`POST /readings`, `POST /readings/csv`), point-in-time revision history, automatic `23:05` local scheduling with missed-run catch-up, versioned immutable forecast runs, rolling metrics, and dynamic recommendations.

### Quick configuration & helper scripts

1. Copy `.env.example` to `.env` (or export environment variables in PowerShell):
   ```powershell
   $env:ENERGIX_API_KEY = "replace-with-strong-random-api-key"
   ```
2. Run Simulation Replay or Live test ingestion CLI helpers against a running backend (`.\start_app.ps1`):
   ```powershell
   python scripts/replay_demo.py --api-key $env:ENERGIX_API_KEY --steps 72 --reset
   python scripts/ingest_readings.py --api-key $env:ENERGIX_API_KEY --hours 240 --trigger-forecast
   ```

### Connecting a future physical meter, backups & campus model retraining

- **Connecting a physical meter gateway:** Register the campus building in the SQLite `buildings` table with its IANA timezone (e.g. `Asia/Kolkata`) and explicit `model_applicable` setting, then configure the telemetry gateway to `POST /readings` with header `X-API-Key: <ENERGIX_API_KEY>`, hourly-aligned timezone-aware ISO-8601 timestamps, `kwh >= 0.0`, and an explicit non-test `source`.
- **Database backup and restore (WAL-safe):** Run Python's online SQLite backup API while the server runs:
  ```powershell
  python -c "import sqlite3; src=sqlite3.connect('runtime/energix.sqlite3'); dst=sqlite3.connect('runtime/energix.backup.sqlite3'); src.backup(dst); dst.close(); src.close()"
  ```
  To restore, stop the backend (`Ctrl+C`), replace `runtime/energix.sqlite3` (and clear any stale `-wal`/`-shm` files), and restart.
- **Retraining & validating a campus-specific model:** Collect at least 90+ aligned hourly days of campus sub-meter + weather observations, train and evaluate strictly out-of-sample on a chronological split via `model/`, verify baseline improvement before updating `model/artifacts/`, and keep `model_applicable=0` until calibrated.

See [docs/REALTIME_ARCHITECTURE.md](docs/REALTIME_ARCHITECTURE.md), [docs/REALTIME_API.md](docs/REALTIME_API.md), and [docs/REALTIME_VERIFICATION.md](docs/REALTIME_VERIFICATION.md) for full details and honest deployment boundaries.
