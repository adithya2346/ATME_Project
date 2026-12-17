# AI-based energy consumption forecasting and optimization

Member 1 supplies reproducible data, hourly electricity forecasts and honest evaluation for
a three-person campus-energy hackathon. Members 2 and 3 can use the outputs to identify peaks,
build recommendations and present consumption patterns. Forecasts alone do **not** prove
achievable energy savings.

**Current outputs: real historical BDG2 data and verified model metrics. These are not our campus.**
The forecast origin is **2017-12-31 23:00 local standard time**; the next 24 hours are
**2018-01-01**, not a forecast for today's date.

## Setup and execution

Python **3.11** is required. On Windows:

```powershell
py -3.11 -m venv model/.venv
.\model\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m model.run
python -m pytest model/tests -v
```

The prepared environment is `model/.venv`, running Python 3.11.16. If using `uv`:

```powershell
uv venv --python 3.11 model/.venv
uv pip install --python model/.venv/Scripts/python.exe -r requirements.txt
.\model\.venv\Scripts\python.exe -m model.run
.\model\.venv\Scripts\python.exe -m pytest model/tests -v
```

On Linux/macOS use `python3.11 -m venv model/.venv` and `source model/.venv/bin/activate`.
Run commands from the repository root. The stack is NumPy, pandas, SciPy, CPU LightGBM,
pytest and the standard library. No GPU, paid API, AI service or database is required.
Installed dependency compatibility was checked with `uv pip check`.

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
    I --> J[Member 2 API]
    J --> K[Member 3 dashboard]
```

```text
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

## Team integration handoff

Consume these four files, retaining exact schemas and treating empty CSV fields as missing:

```csv
timestamp,building_id,kwh,temp_c
```

`clean.csv`: historical hourly consumption and temperature, sorted by building then timestamp.
Use for consumption endpoints, historical charts, daily totals and weather comparisons.

```csv
timestamp,building_id,actual_kwh,predicted_kwh
2017-12-02T00:00:00,Hog_education_Casandra,740.9680000000003,739.5236877736633
```

`forecast.csv`: **2,232 rows = 720 test + 24 future hours per building**. Future actuals are empty.
Historical missing actuals would also be empty, so select future rows using
`timestamp > source.forecast_origin`, not null actuals alone. Use for actual-versus-predicted charts,
next-day demand totals and peak-hour identification.

```json
{"mape": 9.67279481420204, "baseline_mape": 11.88684802549154}
```

`metrics.json`: exact two-key percentage contract. Full metrics are in `model/artifacts/evaluation.json`.

`source.json` metadata contract:

| Fields | Meaning |
|---|---|
| mode | `sample`, `synthetic`, or `real` |
| dataset_name, source_url, license | Attribution and authenticity |
| training_status | `not_started`, `running`, `completed`, or `failed` |
| metrics_verified | True only after successful final validation/publication |
| building_ids | Sorted stable identifiers; do not hardcode `B1` |
| frequency, energy_unit, temperature_unit | `hourly`, `kWh`, `C` |
| forecast_horizon_hours | 24 |
| timezone | Naive local-standard-time convention |
| data_start, data_end, forecast_origin | History bounds and future cutoff |
| generated_at | UTC generation timestamp, distinct from dataset time |
| run_id, output_sha256 | Publication identity and hashes of the three data contracts |

**Consistent read protocol:** read source metadata and require `completed` plus `metrics_verified=true`;
read the CSVs/metrics and verify their hashes; re-read source and require the same completed `run_id`.
Retry during a run or if identity changes. Files are atomically replaced individually, not as one
filesystem transaction. Failed runs mark metrics unverified even if older outputs remain.

Member 2: filter by building, convert empty actuals to JSON `null`, compute daily/peak summaries,
and use forecasts with separately justified recommendation/tariff assumptions.
Member 3: selectors from `building_ids`, historical and next-day charts, peak cards, error comparison,
and prominent real/synthetic/sample plus verified/unverified badges. Label these as historical
external-site data, not our campus or live forecasts. No teammate modules are implemented here.

## Tests and troubleshooting

```powershell
python -m pytest model/tests -v
```

Tests cover deterministic acquisition, explicit fallback modes, LFS rejection, gap causality and
provenance, sites/duplicates/hourly alignment, training-only statistics, hand-calculated lags and
rolling means, building isolation, future-data mutations, test-independent tuning, original-label
eligibility, fallback chains, metric arithmetic and masks, serialization, exact future counts,
and a complete temporary-root pipeline. See `model/PLAN.md` for execution evidence.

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
