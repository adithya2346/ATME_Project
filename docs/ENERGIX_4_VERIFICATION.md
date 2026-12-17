# ENERGIX 4.0 verification evidence

## Executed verification checks

| Check | Observed result |
|---|---|
| `git fetch origin --prune` & `git branch -f main origin/main` | Exit 0; clean feature branch `feat/energix-4-user-experience-intelligence` from `f935086` |
| Member 1 5 legacy SHA-256 digests (`reproducibility.json` vs CI rule) | Verified identical (`data/clean.csv`, `data/forecast.csv`, `data/metrics.json`, `evaluation_model.txt`, `model.txt`) |
| `alembic upgrade head` | Exit 0; migrated through `0004_v4_workflows_reports` on PostgreSQL 16 (`energix-postgres`) |
| Postgres backup & restore drill (`pg_dump` -> `energix_restore_verify` -> `DROP DATABASE`) | Exit 0; restored schema `0004_v4_workflows_reports` and 24 building rows cleanly |
| `notebooks/build_and_verify.py` | Exit 0; generated & executed all 5 `.ipynb` notebooks against real registries & artifacts |
| `python -m universal.v4_benchmark` | Exit 0; Global XGBoost Seen WAPE 10.572% / Unseen 10.205% vs LightGBM 12.099% / 10.641%; Cold-start MAE 60.85 kWh |
| `python -m universal.classification` | Exit 0; 4-model 5-fold site-disjoint CV (LightGBM 0.4819, XGBoost 0.4716, RF 0.4485, LR 0.3761 Macro F1) |
| `model/.venv/Scripts/python.exe -m pytest -v` | Exit 0; **198 passed, 0 failed, 0 skipped**, 1 external Starlette/httpx warning (58.53s) |
| `cd frontend ; npm run lint` | Exit 0; **0 ESLint errors** |
| `cd frontend ; npm run test` | Exit 0; **4 test files, 9 Vitest tests passed** |
| `cd frontend ; cmd /c npm run build` | Exit 0; `tsc -b` + Vite build (`dist/assets/index-*.js` **26.24 kB**, max chart vendor **443.76 kB** lazy-loaded) |

## Explicit Honest Scope & Blocked Items

- Physical meter hardware (Modbus-TCP PLC, live MQTT broker, physical ATME campus meters) is NOT attached locally; `POST /api/v1/meters/gateway-probe` cleanly reports `UNREACHABLE` without fabricating telemetry.
- External NILM & residential smart-meter datasets (`uk_dale`, `redd`, `refit`, `low_carbon_london`, `iawe`) remain **BLOCKED** unless manually supplied by the user (`nilm/refit.py`).
- All tariff savings figures (`₹8/kWh`, `0.71 kg CO₂/kWh` or custom schedules) are illustrative estimates, and forecasting accuracy improvements do not constitute measured energy savings.
