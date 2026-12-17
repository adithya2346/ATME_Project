# ENERGIX AI 4.0 — Universal Energy Forecasting, Intelligence & Appliance Platform

Full-stack multi-domain electricity forecasting, guided real-data onboarding, anomaly investigation workflows, tariff-aware optimization, multi-format reporting, PostgreSQL persistence, and Non-Intrusive Load Monitoring (NILM) platform built upon the preserved ENERGIX AI baseline.

- **Preserved Historical Benchmark (2016–2017 Hog BDG2 Education):** LightGBM MAPE **9.673%** vs Weekly Seasonal Baseline **11.887%** (`18.63%` relative error reduction on Dec 2–31, 2017 holdout; NOT measured energy savings).
- **Multi-Model Benchmarking & Served Universal Pipeline (`universal/`, `universal/artifacts/served_pipeline_evaluation.json`):**
  - `universal_xgb_residual.json` (which was previously fitted to in-sample training residuals and selected on test metrics) is **disabled by default in serving** (`enable_xgb_residual: false`).
  - **Served Global Pipeline (residual disabled):** Seen holdout (`135,682` rows): Global XGBoost WAPE **10.572%** (MAE **13.2598 kWh**) vs Global LightGBM **12.099%** (MAE **15.1756 kWh**) and Weekly Baseline **18.430%**; Unseen holdout (`82,651` rows): Global XGBoost WAPE **10.205%** (MAE **7.0934 kWh**) vs Global LightGBM **10.641%** (MAE **7.3967 kWh**) and Weekly Baseline **15.296%**; End-to-end 20-building `predict_next_24h` (`480` rows): Global XGBoost WAPE **3.725%** (MAE **4.6089 kWh**) vs Global LightGBM **3.941%** (MAE **4.8768 kWh**) and Weekly Baseline **5.690%**.
  - **Limited-Data (<24h) Behavior:** `coldstart_lgbm.txt` scored WAPE **87.55%** with area (**95.92%** without) vs **80.37%** for the domain median baseline in benchmark evaluations (with temperature inputs that live serving may lack); therefore `<24h` requests (at least 2 hourly points) serve `domain_median_baseline` labeled `confidence_level="low"`, while coarser-than-hourly uploads return HTTP `400`.
  - **Personalization Validation Gate:** Chronological 3-way split (`train -> gap -> val -> gap -> test`) selecting among **Local LightGBM**, **Global Blend**, and **Ridge Calibration** on `val` and evaluating the winner once on untouched `test` (`personalize_and_evaluate_building`), with 1-click rollback.
  - **Guided Real-Data Historical Import (`universal/importer.py`):** Self-service dry-run + chunked PostgreSQL import of verified BDG2, UCI Household, and UCI Steel facilities tagged strictly as `historical_data`.
  - **Verified EDA Notebooks (`notebooks/01..05`):** Reproducible executed `.ipynb` notebooks against the canonical registry and holdout artifacts.
- **Part B 1-Minute NILM (`nilm/`, `nilm/artifacts/nilm_deployed_evaluation.json`):** Deployed model `nilm_cnn_lstm_multitask_v2` (`CausalSeq2PointCNNLSTM`, version `2.0.0`, `window_size=60`, `in_channels=8`) evaluated without retraining chronologically on **2,075,259** 1-minute observations (`uci_household_power_nilm`, CC BY 4.0): Test Macro MAE **58.9291 W** vs Empirical Baseline **103.4138 W** (Macro F1 **0.6093** vs **0.5174**), **0** energy conservation violations across `298,642` test points, explicit `unallocated_residual`, `is_measured = false` provenance, and hard `422 INSUFFICIENT_RESOLUTION` / `DOMAIN_INCOMPATIBLE` safeguards. Per-circuit test recall (F1): `kitchen_submeter` **0.5383** (`0.6348`), `laundry_submeter` **0.1782** (`0.2664`), `hvac_water_heater` **0.9638** (`0.9266`). UK-DALE, MIT REDD, REFIT, Low Carbon London, and iAWE remain marked `BLOCKED` without local archives/credentials.
- **PostgreSQL 16 + Hardened FastAPI + Modular React/Vite UI:** Alembic migrations (`0001` through `0005`), `HttpOnly` cookie + CSRF auth with JWT revocation (`/api/v1/auth/logout`), org-isolated persisted `BackgroundJob` analysis runs, single-worker (`--workers 1`) in-memory endpoint rate limiting, SSRF-hardened connectors, persisted anomaly acknowledge/resolve, recommendation status tracking, CSV + printable HTML/PDF reports, and a modular lazy-loaded React + Recharts SPA. Staging and production require PostgreSQL (`ENERGIX_DATABASE_URL`); `ENERGIX_DB_PATH` SQLite mode is strictly an explicit local/test-only option.

> **Honest Scope Disclosures:** External datasets (BDG2, UCI ID 235, UCI ID 851) are historical records, NOT live ATME campus meter hardware. Physical submeter plugs and real-time campus meter feeds remain unverified in hardware (TCP/HTTP gateway probes fail explicitly as `UNREACHABLE` when offline).

## Setup and Execution (Python 3.11 + PostgreSQL 16 + Node 22 — No Docker Required)

1. **Configure PostgreSQL 16 & run Alembic migrations:**
   Install PostgreSQL 16 locally (or use a managed PostgreSQL database such as Render Postgres), set `ENERGIX_DATABASE_URL`, and apply migrations:
   ```powershell
   $env:ENERGIX_DATABASE_URL="postgresql+psycopg://<user>:<password>@127.0.0.1:5432/energix"
   .\model\.venv\Scripts\python.exe -m alembic upgrade head
   ```
   See `.env.example` for all supported configuration variables (`ENERGIX_JWT_SECRET`, `ENERGIX_ALLOWED_ORIGINS`, etc.).

2. **Install Python dependencies & run full test suite:**
   ```powershell
   uv venv --python 3.11 model/.venv
   uv pip install --python model/.venv/Scripts/python.exe -r requirements.txt
   .\model\.venv\Scripts\python.exe -m pytest -v
   ```
   One-command startup for FastAPI + React UI (or pass `-Ui Streamlit`):
   ```powershell
   .\start_app.ps1
   ```
   Or start manually in two terminals (`http://127.0.0.1:8000/docs` and `http://127.0.0.1:5173`):
   ```powershell
   .\model\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   cd frontend; npm install; npm run lint; npm run test; npm run build; npm run dev -- --host 127.0.0.1 --port 5173
   ```

3. **Render Backend Deployment (`render.yaml`):**
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn api.main:app --host 0.0.0.0 --port $PORT --workers 1`
   - **Required Render Environment Variables:** `ENERGIX_ENV=production`, `ENERGIX_DATABASE_URL` (Render PostgreSQL connection string), `ENERGIX_JWT_SECRET` (random >=32 chars), `ENERGIX_ALLOWED_ORIGINS` (your frontend origin URLs). Run `python -m alembic upgrade head` against your Render database before serving traffic.

3. **Optional Training & Notebook Scripts:**
   ```powershell
   .\model\.venv\Scripts\python.exe -m model.run                  # Preserved legacy Hog BDG2 pipeline
   .\model\.venv\Scripts\python.exe -m universal.forecasting      # Part A Universal + Industrial models
   .\model\.venv\Scripts\python.exe -m universal.v4_benchmark     # XGBoost Global/Single-Building & Cold-Start benchmark
   .\model\.venv\Scripts\python.exe -m universal.classification   # 4-model site-disjoint classifier comparison
   .\model\.venv\Scripts\python.exe notebooks/build_and_verify.py # Regenerate & execute notebooks/01..05
   .\model\.venv\Scripts\python.exe -m nilm.models                # Part B CausalSeq2PointCNN 1-min NILM
   ```

## Architecture & Key Directories

```text
.github/workflows/ci.yml       Python 3.11 + PostgreSQL 16 + Alembic + Pytest + React Vite CI
render.yaml                    Render Web Service deployment blueprint (FastAPI backend)
alembic/versions/              Schema migrations: 0001 through 0005_job_organization_id
db/                            SQLAlchemy 2.x ORM models, session readiness, repositories, SQLite migrator
universal/                     Part A datasets, preprocessing, classifier, LightGBM/Ridge forecaster, industrial, anomaly, optimization
nilm/                          Part B 1-min dataset registry, preprocessing, PyTorch CausalSeq2PointCNN, estimation & personalization
api/
  main.py                      FastAPI app, CORS, preserved legacy routes + router mounts
  realtime_routes.py           Mode A/B/C replay & realtime endpoints
  v1_routes.py                 Multi-org auth, PostgreSQL CRUD, ingestion, forecast/personalization jobs, optimization
  nilm_routes.py               Authenticated /api/v1/appliances* & /api/v1/nilm/* endpoints
frontend/                      Primary React + Vite + TypeScript + Tailwind SPA (`HttpOnly` cookie auth, URL routing, Recharts, zero mocks)
dashboard/                     Preserved Member 3 Streamlit + Plotly alternate demo UI (strictly fails closed without fake sample data)
recommend/                     Tariff assumptions, 4-rule optimization engine & validated savings helpers
docs/                          Architecture, security, pitch/demo guides, and archived audit notes (docs/archive/)
data/ & model/                 Preserved Member 1 Hog BDG2 datasets, contracts, and SHA-256 verified models
tests/                         API, recommendation, real-time, PostgreSQL, Part A Universal, and Part B NILM suites
```

### UI Surfaces & Ownership Roles

| Surface | Entrypoint | Status & Intended Use |
| :--- | :--- | :--- |
| **Primary Web UI (React 19 + Vite SPA)** | `frontend/` (`http://127.0.0.1:5173/`, HTTPS staging `https://localhost:8443/`) | **Primary platform UI** — `HttpOnly` cookie + CSRF auth, URL routing (`/app/*`), PostgreSQL multi-org workspace, sequential AI Energy Intelligence pipeline (XGBoost -> NILM -> Recommendations), NILM, anomaly & report workflows. |
| **Alternate Demo UI (Streamlit)** | `dashboard/app.py` (`http://127.0.0.1:8501/`) | **Alternate Member 3 hackathon/demo UI** — preserved read-only Plotly showcase over `/buildings`, `/forecast`, `/recommendations`, `/metrics` and offline CSV artifacts (`./start_app.ps1 -Ui Streamlit`). |

## Dataset, attribution and acquisition modes

Source: [Building Data Genome Project 2](https://github.com/buds-lab/building-data-genome-project-2).
Attribution: Miller, C., Kathirgamanathan, A., Picchetti, B. et al., *The Building Data Genome
Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition*,
Scientific Data 7, 368 (2020), [doi:10.1038/s41597-020-00712-x](https://doi.org/10.1038/s41597-020-00712-x).
The repository [LICENSE](https://github.com/buds-lab/building-data-genome-project-2/blob/master/LICENSE)
is titled “Attribution-ShareAlike 4.0 Unported”; preserve attribution and its share-alike terms
when redistributing derived data (see [data/ATTRIBUTION.md](data/ATTRIBUTION.md)). This describes the dataset, not a new code license.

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
- **Demo preparation:** Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/PITCH_OUTLINE.md](docs/PITCH_OUTLINE.md), and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Start with `.\start_app.ps1` (or `.\start_app.ps1 -Ui Streamlit` for the alternate Member 3 view), confirm **REAL** + **VERIFIED** badges, switch buildings in the sidebar, and state clearly that `18.63%` is forecasting error reduction and `2018-01-01` is the dataset's forecast horizon.

## Tests and troubleshooting

```powershell
python -m pytest -q -rs
cd frontend; npm run lint; npm run typecheck; npm test -- --run; npm run build
```

Run both suites with `ENERGIX_DATABASE_URL` and `ENERGIX_TEST_DATABASE_URL` pointed at a disposable PostgreSQL 16 database (and `ENERGIX_DB_PATH` unset so PostgreSQL tests do not fall back to SQLite or skip). See CI checks in `.github/workflows/ci.yml`.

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

The platform supports three isolated operating modes backed primarily by PostgreSQL 16 (`ENERGIX_DATABASE_URL`, mandatory in staging/production) or an explicit local/test-only SQLite file (`ENERGIX_DB_PATH`, rejected in staging/production) alongside the verified forecasting artifacts without altering historical benchmark CSV/JSON results:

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
