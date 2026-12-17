# ENERGIX AI — System Architecture

This document describes the **actual** repository implementation. Components that do not exist
in the codebase are not shown.

---

## 1. End-to-end data and control flow

```mermaid
flowchart TB
    subgraph M1["Member 1 — data/ + model/ (read-only for Members 2 and 3)"]
        A["BDG2 historical dataset\n(Hog site, US/Central, hourly electricity + weather)"]
        B["data/get_data.py\nacquisition, caching, source validation"]
        C["model/clean.py\nhourly cleaning, provenance, chronological splits"]
        D["model/features.py\npast-only lags and rolling means"]
        E["model/train.py\nLightGBM training + validation selection"]
        F["model/evaluate.py\nMAPE / MAE / RMSE vs weekly baseline"]
        G["model/predict.py\n30 daily test batches + 24 future hours"]
        H["data/clean.csv\ndata/forecast.csv\ndata/metrics.json\ndata/source.json"]
    end

    subgraph M2["Member 2 — api/ + recommend/"]
        I["api/main.py (FastAPI)\n/buildings /forecast /metrics /recommendations"]
        J["recommend/engine.py + rules\nnight / weekend / peak / spike detection"]
        K["recommend/savings.py\nestimate_savings() at INR 8.00/kWh"]
    end

    subgraph M3["Member 3 — dashboard/ + docs/"]
        L["dashboard/data_access.py\nAPI calls, validation, offline fallback"]
        M["dashboard/app.py\nStreamlit + Plotly UI"]
        N["dashboard/sample_data/\nclearly labelled SAMPLE fallback"]
    end

    A --> B --> C --> D --> E --> F --> G --> H
    H --> I
    H --> J --> K --> I
    I --> L --> M
    N -.-> L
    H -.->|offline fallback| L
```

---

## 2. Request sequence for a dashboard interaction

```mermaid
sequenceDiagram
    participant U as User (judge)
    participant S as Streamlit dashboard (app.py)
    participant DA as data_access.py
    participant API as FastAPI backend (api/main.py)

    U->>S: Open dashboard
    S->>DA: get_buildings()
    DA->>API: GET /buildings
    API-->>DA: { "buildings": [...], "data_source": "real" }
    DA-->>S: BuildingsResult
    U->>S: Select a building
    par Forecast, metrics, recommendations
        S->>DA: get_forecast(building_id)
        DA->>API: GET /forecast?building_id=...
        API-->>DA: 744 records (720 historical + 24 future)
    and
        S->>DA: get_metrics()
        DA->>API: GET /metrics
        API-->>DA: { mape, baseline_mape } + verification headers
    and
        S->>DA: get_recommendations(building_id)
        DA->>API: GET /recommendations?building_id=...
        API-->>DA: [ { title, reason, saving_kwh, saving_inr } ]
    end
    S-->>U: KPIs, charts, performance card, recommendation cards
```

If any API call fails, `data_access.py` degrades gracefully instead of raising:

```mermaid
flowchart LR
    P["API request"] --> Q{"Success?"}
    Q -->|Yes| R["Use verified API data\nlabel = REAL"]
    Q -->|No| S{"data/forecast.csv\navailable?"}
    S -->|Yes| T["Use local forecast data\nlabel = OFFLINE"]
    S -->|No| U2{"dashboard/sample_data/\navailable?"}
    U2 -->|Yes| V["Use labelled sample data\nlabel = SAMPLE"]
    U2 -->|No| W["Show clear 'unavailable' message\nno values fabricated"]
```

---

## 3. API contracts consumed by the dashboard

| Endpoint | Method | Response shape | Dashboard use |
|---|---|---|---|
| `/buildings` | GET | `{ "buildings": [str], "data_source": str }` | Dynamic building selector |
| `/forecast?building_id=` | GET | `[ { timestamp, actual_kwh, predicted_kwh } ]` (744 per building) | Historical chart, next-24h KPIs & chart |
| `/metrics` | GET | `{ "mape": float, "baseline_mape": float }` + headers `X-Metrics-Verified`, `X-Data-Mode`, `X-Training-Status` | Model performance card (only when verified) |
| `/recommendations?building_id=` | GET | `[ { title, reason, saving_kwh, saving_inr } ]` | Recommendation cards |

Errors are returned as `{ "detail": str }` and are shown as plain, non-technical messages.

---

## 4. Data contracts

| File | Owner | Schema | Notes |
|---|---|---|---|
| `data/clean.csv` | Member 1 | `timestamp, building_id, kwh, temp_c` | 52,632 rows, 2016-01-01 → 2017-12-31 |
| `data/forecast.csv` | Member 1 | `timestamp, building_id, actual_kwh, predicted_kwh` | 2,232 rows = 720 test + 24 future per building |
| `data/metrics.json` | Member 1 | `{ "mape", "baseline_mape" }` | 9.6728 / 11.8868 |
| `data/source.json` | Member 1 | metadata incl. `mode`, `metrics_verified`, `forecast_origin` | authenticity + verification flags |
| `model/artifacts/evaluation.json` | Member 1 | overall + per-building metrics | offline metrics fallback |

---

## 5. Verified constants surfaced by the dashboard

- Forecast origin: **2017-12-31 23:00:00**; forecast window: **2018-01-01** (24 hours).
- Historical evaluation period: **December 2–31, 2017** (720 hours per building).
- Model MAPE **9.673%**, baseline MAPE **11.887%**, forecasting error reduction **18.63%**.
- Recommendation estimate period: **731 days (2016-01-01 to 2017-12-31)**, tariff assumption **INR 8.00/kWh**.
- Dataset: **BDG2**, `site_id = Hog`, **US/Central**, naive local standard time.

---

## 6. Team responsibilities

| Member | Ownership | Delivered components |
|---|---|---|
| **Member 1** | `data/`, `model/`, `README.md`, `requirements.txt` | Data acquisition/cleaning, past-only feature engineering, LightGBM training, evaluation vs baseline, future forecasts |
| **Member 2** | `api/`, `recommend/` | FastAPI endpoints, recommendation rules, savings calculator with documented assumptions |
| **Member 3** | `dashboard/`, `docs/` | Streamlit + Plotly dashboard, data-access/offline layer, dashboard tests, pitch outline, demo script, this architecture doc |

Ownership boundaries are enforced: Members 2 and 3 never modify `data/`, `model/`, `README.md`
or the root `requirements.txt`.

---

## 7. Technology choices

- **Python 3.11** is the project's declared target (Member 1's model environment).
- **FastAPI + Uvicorn** for the backend (Member 2).
- **Streamlit + Plotly + pandas + requests** for the dashboard (Member 3).
- **pytest** for tests (`model/tests/`, `tests/`, `dashboard/tests/`).
- Historical read-only endpoints require no database (`data/*.csv` & `data/*.json`). Dynamic ingestion and simulation replay use Python standard-library **SQLite (WAL mode)** at `runtime/energix.sqlite3` without external brokers (no Redis, Celery, or Docker required).

---

## 8. Real-time & simulation replay extension

The integrated architecture extends `/buildings`, `/forecast`, `/metrics`, and `/recommendations` with a modular `realtime/` package and three isolated UI modes (`HISTORICAL`, `SIMULATION REPLAY`, `LIVE`). See [docs/REALTIME_ARCHITECTURE.md](REALTIME_ARCHITECTURE.md) and [docs/REALTIME_API.md](REALTIME_API.md) for SQLite schemas, `X-API-Key` security, `BDG2-CST`/UTC timezone semantics, `23:05` scheduling, and rolling out-of-sample evaluation.
