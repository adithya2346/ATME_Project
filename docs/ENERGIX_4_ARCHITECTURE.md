# ENERGIX 4.0 architecture summary

- **Storage & Migrations:** PostgreSQL 16 managed via SQLAlchemy 2.x + Alembic revisions `0001_initial_part_a` -> `0002_part_b_nilm` -> `0003_part_a_realtime_pg` -> `0004_v4_workflows_reports` (`anomalies` workflow notes/acknowledgment, `recommendation_statuses`, `revoked_tokens`).
- **ML & Data Modules (`model/`, `universal/`, `nilm/`):**
  - Preserved Member 1 BDG2 pipeline (`9.673%` vs `11.887%` MAPE).
  - Universal forecasters (`universal/forecasting.py`, `universal/v4_benchmark.py`): LightGBM (`universal_lgbm.txt`), XGBoost (`universal_xgb.json`), Ridge (`universal_ridge.joblib`), and Lag-Free Cold-Start (`coldstart_lgbm.txt`).
  - Progressive Personalization (`universal/personalization.py`): chronological holdout gate comparing Local LightGBM, Global Blend, and Ridge Calibration with 1-click rollback.
  - Guided Importer (`universal/importer.py`), Reports (`universal/reports.py`), Consumption Severity (`universal/consumption.py`), Connectors (`universal/connectors.py`), and 5 executable EDA/eval notebooks (`notebooks/01..05`).
- **Frontend (`frontend/`):** Modular Vite + React 19 SPA with lazy-loaded route modules (`Overview`, `Consumption`, `Reports`, `Forecasting`, `Buildings & Import`, `Live & Replay`, `Insights`, `Circuit NILM`, `Models & Data`, `Settings`), guided onboarding wizard, `@tanstack/react-query` cache cleared on logout, Recharts lazy chunk splitting (`26.24 kB` entry JS), Vitest + Testing Library, and ESLint.

- **UI Roles & Deployment Separation (`F-13`):**
  - **Primary Web UI (`frontend/`, ports `5173` dev / `8443` Caddy HTTPS staging):** Production-path React + Vite SPA using `HttpOnly` cookie sessions + double-submit CSRF, History API `/app/<page>` URL routing (preventing collisions with backend `/buildings`, `/forecast`, `/replay/*` routes), and full PostgreSQL / AI Energy Intelligence / NILM / Reporting workflows.
  - **Alternate Demo UI (`dashboard/app.py`, port `8501`):** Preserved Member 3 Streamlit + Plotly hackathon/demo application; kept strictly separate for read-only historical/replay demonstrations (`./start_app.ps1 -Ui Streamlit`).
