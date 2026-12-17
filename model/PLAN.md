# Member 1 implementation plan

Goal: reproducible, honestly evaluated hourly forecasts for three education buildings.
Architecture: pandas hourly frames, past-only features, one global LightGBM model,
frozen daily walk-forward test predictions, separate deployment refit.
Tech stack: Python 3.11, NumPy, pandas, LightGBM, pytest.
Spec: user-provided Member 1 build request, 2026-12-17.

Only data/, model/, README.md and requirements.txt are owned. No teammate edits.
Execute inline; use tests before each substantive component. Keep progress here.

## Decisions
- Use the supplied design and continue automatically as explicitly requested.
- Keep plan/environment under model/ because docs/ belongs to Member 3.
- Keep local standard wall-clock timestamps for BDG2, without invented UTC offsets.
- A complete short gap can only be identified once its closing observation arrives.
  Record that availability time separately and mask imputed values at earlier origins.
- Use target-relative lags of at least 24 hours; daily batches share a midnight-minus-one-hour origin.
- Use the cleaned BDG2 release as supplied; disclose upstream retrospective filtering.
- Holiday feature: only fixed New Year/Christmas indicator, explicitly not a campus calendar.

## Sequential tasks and verification
1. Skeleton: sample clean/forecast/metrics/source contracts; validate exact schemas.
2. Acquisition: inspect official files, units/license; bounded cached download; synthetic seed 42.
   Test deterministic generation, LFS/malformed rejection and explicit-mode failure.
3. Cleaning: clean(raw, weather, metadata, train_end) returns hourly frame/provenance/report.
   Test duplicate policy, short/long gaps, site joins, invalid values and training-only thresholds.
4. Features/splits: build_features(clean, provenance, origins) and chronological boundaries.
   Test hand-calculated lags/rolling means, isolation and unavailable-observation mutations.
5. Training/evaluation: validation-only selection, frozen test model; metrics on common masks.
   Test missing/imputed/zero exclusions, fallback order and frozen evaluation artifacts.
6. Runner: staged publication, status transitions; exactly 744 rows/building (720 test + 24 future).
   Test complete synthetic run in tmp_path, schemas, timestamps, saved models, failed-run status.
7. Run real/auto end to end, all tests, repeat for reproducibility; document measured results.

## Progress
| Phase | Status | Evidence |
|---|---|---|
| 0 Environment | VERIFIED | feat/model; Python 3.11.16; uv pip check: all 13 packages compatible |
| 1 Skeleton | VERIFIED | python -m model.sample: 72 clean + 144 forecast rows; exact headers; explicitly unverified placeholders |
| 2 Acquisition | VERIFIED | python -m data.get_data --source auto: real Hog education trio; 52,632 rows, 2016–2017; cached hashes |
| 3 Cleaning | VERIFIED | actual source clean() executed; no missing electricity/duplicates/invalids; 99.9772% observed weather coverage; gap/site/threshold tests pass |
| 4 Splits | VERIFIED | train before 2017-11-02; validation through 2017-12-01; test 2017-12-02–2017-12-31; shared boundaries tested |
| 5 Features | VERIFIED | hand-calculated lags/rolling means, building isolation, imputation availability and future mutation tests pass |
| 6 Baseline | VERIFIED | lag 168; test MAPE 11.886848%; 100% coverage; imputed history counts recorded |
| 7 Training | VERIFIED | validation chose 31 leaves/256 rounds; model saved; test-target mutation does not affect selection |
| 8 Evaluation | VERIFIED | 2,160 common observed rows; MAPE 9.672795%, MAE 9.845100, RMSE 14.992254; no exclusions |
| 9 Fallback | VERIFIED | weekly, hour-median, invalid prediction, clipping and insufficient-history tests pass |
| 10 Deployment | VERIFIED | independent model.txt; 72 future rows; empty actuals; frozen model/predictions preserved |
| 11 Pipeline | VERIFIED | --source real completed in 11.9s; default command completed in 10.2s; identical five output/model hashes |
| 12 Tests | VERIFIED | Python 3.11.16: 27 passed, 0 failed in 5.70s; temporary-root integration included |
| 13 Documentation | VERIFIED | README reviewed against generated metadata; actual examples/results included |
| 14 Handoff | VERIFIED | contracts/reports/models available; reader protocol and teammate usage documented; teammate code untouched |

Environment inspection error: nested PowerShell expanded $_ before execution in one read-only
repository-tree query. Correct by using a Python inspection script; no project data affected.

## Execution evidence and corrections

Commands were executed from the project root through RTK using `model/.venv/Scripts/python.exe`
unless stated otherwise. No commit or push was made. Files for each phase are listed in the plan
above and the README tree; all implementation and generated outputs stay in Member 1 ownership.

1. **Environment/skeleton:** `git status --short --branch`, `py -0p`, `git switch -c feat/model`,
   `uv venv --python 3.11 model/.venv`, `uv pip install --python model/.venv/Scripts/python.exe -r requirements.txt`.
   Initial TLS, system-certificate and offline install attempts failed. Diagnostic HTTP headers revealed a
   captive-portal login redirect. User authenticated; normal verified-TLS installation succeeded.
   No insecure transport setting was persisted. Python 3.14 temporarily ran acquisition tests while
   dependencies downloaded; every final check ran on 3.11.16.
2. **Skeleton:** `python -m model.sample` verified exact headers, 72/144 rows, sample mode and UNVERIFIED
   placeholder metrics. The completed real pipeline later replaced the fixtures.
3. **Acquisition:** inspected official GitHub tree, actual metadata, meter/weather wiki and LICENSE.
   `python -m data.get_data --source auto --deadline-seconds 900` produced the real trio
   Hog_education_Casandra, Hog_education_Donnie, Hog_education_Jewel; 52,632 rows, 2016-01-01–2017-12-31.
   Tests first failed on missing get_data.py, then 3 passed; later transport regressions increased coverage.
4. **Cleaning/features:** tests failed on absent modules first. After implementation, 9 passed and one
   minimum-history fixture failed because it contained a partial day (100 hours). Corrected it to 96 hours
   to isolate the intended complete-day minimum-history check; 10 passed. A separate actual-source
   clean() execution reported 52,632 rows and weather coverage 0.9997720018239854.
5. **Metrics/prediction/training:** missing-module failures first; implementation yielded 16 passing tests,
   then two training leakage tests passed. Ground truth, common-row metrics and fallback branches verified.
6. **Runner:** schema/integration tests initially failed on absent run.py, then 22 tests passed including
   staged publication, failed-run metadata and independent deployment refit.
7. **Real execution:** `python -m model.run --source real` exited 0: MAPE 9.673% vs 11.887%,
   2,232 forecast rows, 72 future rows, 11.9 seconds. Full measured metrics saved in artifacts/evaluation.json.
8. **Independent read-only review:** reviewer independently ran 22 tests and found HTTP IncompleteRead could
   escape auto fallback. Reproduced with failing test, caught HTTPException, verified both auto and real modes.
   Added per-building raw/operational diagnostics and refreshed socket timeouts. A live HTTPS check caught
   a closed HTTPResponse file pointer at EOF; reproduced, fixed and tested. Repeated live metadata download
   succeeded and validated 272,024 bytes. No substantive model leakage or frozen-evaluation defect found.
9. **Additional leakage checks:** modifying future consumption/weather leaves actual model forecasts unchanged;
   changing a gap closure beyond the origin leaves the batch features unchanged.
10. **Reproducibility:** default `python -m model.run` exited 0 in 10.2 seconds. SHA-256 hashes of clean.csv,
    forecast.csv, metrics.json, evaluation_model.txt and model.txt matched the first run exactly.
    Evidence: artifacts/reproducibility.json. Evaluation gained the requested per-building diagnostics only.
11. **Final verification:** `python -m pytest model/tests -v`: 27 passed in 5.70s, zero failures.
    `uv pip check --python model/.venv/Scripts/python.exe`: all 13 installed packages compatible.
    Pytest cache is configured under model/ to keep generated development files within ownership.

## Remaining limitations

- Historical external-site data, not campus/live consumption; future means 2018-01-01.
- Upstream BDG2 cleaning retrospectively filters outliers/zeros. The module's own preprocessing is causal;
  raw upstream processing cannot be certified from cleaned releases.
- Fixed holiday flags only; no verified local calendar, occupancy, weather forecast, intervals or measured savings.
- Windows/CPU tested; Linux/macOS execution and live teammate API/dashboard integration not run.
- Publication is per-file atomic with source-status/hash protocol, not a multi-file filesystem transaction.
- Cache/hashes reproduce this run; upstream master may change after cache removal.
- Total interactive build time was not instrumented; measured pipeline durations exclude setup/downloads.
