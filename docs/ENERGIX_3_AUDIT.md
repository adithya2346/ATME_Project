# ENERGIX AI 3.0 — Phase 0 Repository Audit

Branch: `feat/energix-universal-intelligence` (created cleanly from verified `feat/realtime-forecasting` `c411a4a`, without touching `main` `bf3a6c8`).

## 1. Baseline Git & Runtime Inspection

- **Remote:** `https://github.com/adithya2346/ATME_Project.git`
- **`origin/main`:** `bf3a6c8` (PRs #1–#4 merged)
- **PR #5 (`feat/realtime-forecasting` `c411a4a`):** `OPEN`, `MERGEABLE`, `CLEAN`, CI `PASS`
- **Tests at Phase 0 start:** `126 passed, 0 failed, 0 skipped` (`27` model, `39` backend/integration, `37` dashboard, `23` realtime/release-gate)
- **Verified Member 1 Artifacts (Untouched):**
  - `data/clean.csv`: `52,632` rows (`2016-01-01`–`2017-12-31`, 3 Hog Education buildings)
  - `data/forecast.csv`: `2,232` rows (`2,160` Dec `2–31, 2017` test + `72` `2018-01-01` horizon)
  - `data/metrics.json`: LightGBM MAPE `9.6728%` vs baseline `11.8868%` (`18.63%` error reduction; MAE `9.8451 kWh`, RMSE `14.9923 kWh`)
  - Local cache already present in `data/raw/`: `electricity_cleaned.csv` (`174.9 MB`), `metadata.csv` (`272 KB`, spanning `617` Education, `307` Office, `168` Lodging/residential, `166` Public services, `204` Assembly, `13` Manufacturing/industrial, `12` Retail, `15` Warehouse), `weather.csv` (`19.4 MB`).

## 2. Host Hardware & External Dependency Findings

- **Python:** `3.11.16` (`model/.venv`)
- **GPU:** `NVIDIA GeForce RTX 4060 Laptop GPU` (`8,188 MiB` VRAM); ~`344 GB` free on `C:`
- **Node / npm:** `v26.13.1` / `11.4.1` (ready for `frontend/` Vite + React + TypeScript build)
- **PostgreSQL / Docker:** No native Postgres daemon running; `docker.exe` installed with Docker Desktop daemon stopped (user authorized attempting Docker Desktop startup + live Postgres `docker-compose.yml` verification in Phase A9)
- **Frontend (`Phase A12`):** No pre-existing Lovable repo/folder present in `ATME_Project` or local workspace (user authorized building a clean React + Vite + TypeScript frontend in `frontend/` explicitly labelled as a new React UI alongside preserved Streamlit reference)
- **Candidate Datasets Verified Reachable (`HTTP 200`):**
  - Residential: UCI Individual Household Electric Power Consumption (`ID 235`, CC BY 4.0) + BDG2 `Lodging/residential`
  - Commercial/Education: BDG2 cached `Office`, `Retail`, `Public services`, `Education`
  - Industrial: UCI Steel Industry Energy Consumption (`ID 851`, CC BY 4.0) + BDG2 `Manufacturing/industrial`
  - NILM (`Part B`): CEDA Archive `UK-DALE-2017` requires checking unauthenticated archive files vs CEDA login boundary; MIT `redd.csail.mit.edu` timed out (official server offline; Zenodo `10.5281/zenodo.13917372` API search returned 403 — will test direct public NILM mirrors and UCI Household submeters cleanly in Part B without bypassing any access gate).

## 3. Defects Identified (P0–P3)

| ID | Severity | Location | Finding | Resolution Plan |
|---|---|---|---|---|
| P0-1 | P0 | `api/main.py` (`SAMPLE_BUILDINGS`, `SAMPLE_FORECAST_DATA`, `ALLOW_SAMPLE_MODE`) & `dashboard/` (`sample_data/forecast_sample.csv`) | Hardcoded fake buildings (`B1`–`B5`) and fabricated sample forecasts ship in runtime code/paths | Remove all fake sample fallback paths from production code (`api/main.py`, `dashboard/data_access.py`, delete `dashboard/sample_data/`); return `503`/`DATA UNAVAILABLE` cleanly (Phase 1). |
| P1-1 | P1 | `model/` & `realtime/` | Forecasting models recognize only 3 trained `Hog_education_*` building IDs; no multi-domain or unseen-building generalization | Build domain-agnostic canonical preprocessing + universal/category/personalized/industrial models on real multi-domain datasets (Phases A1–A6). |
| P1-2 | P1 | `realtime/storage.py` | Operational storage uses SQLite only; no multi-org/user RBAC or PostgreSQL schema | Add PostgreSQL + Alembic schema, Docker Compose, SQLite migrator, multi-org JWT/API-key auth (Phases A9–A11). |
| P1-3 | P1 | `dashboard/` | Streamlit reference only; no modern React/TypeScript SPA | Build live API-connected React/TypeScript frontend in `frontend/` keeping Streamlit intact (Phase A12). |
| P1-4 | P1 | Missing `nilm/` | No appliance-level NILM disaggregation pipeline | Implement Part B only after Part A release gate passes cleanly (Phases B1–B7). |
| P2-1 | P2 | `tests/test_api.py`, `dashboard/tests/test_data_access.py` | Several legacy tests explicitly test `SAMPLE_` mode fallback behavior | Update legacy sample fallback tests cleanly to verify strict `DATA UNAVAILABLE` / HTTP error behavior without fake data (Phase 1). |
