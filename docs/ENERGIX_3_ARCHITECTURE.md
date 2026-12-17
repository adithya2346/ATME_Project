# ENERGIX AI 3.0 — System Architecture

ENERGIX AI 3.0 upgrades the preserved historical campus prototype into a multi-domain electricity forecasting, anomaly detection, tariff optimization, PostgreSQL persistence, and Non-Intrusive Load Monitoring (NILM) platform.

```mermaid
flowchart TB
    subgraph Sources["1. Real Datasets & Telemetry Ingestion"]
        D1["BDG2 Multi-Site Hourly (72 verified Cohort + 1,180 Classifier)"]
        D2["UCI Household Power (ID 235) — 1-min & 15-min/1h"]
        D3["UCI Steel Industry (ID 851) — 15-min PF/Shift & 1h"]
        M1["Authenticated JSON / CSV Meter Ingestion (/api/v1/readings/*)"]
    end

    subgraph PartA["2. Part A — Universal Forecasting & Intelligence"]
        P1["universal/preprocessing.py (Causal gap fill <=3h, UTC alignment, unit scaling)"]
        P2["universal/classification.py (Site-disjoint LightGBM, abstains <0.55 to UNKNOWN)"]
        P3["universal/forecasting.py (Scale-normalized LightGBM + Ridge + Level 0-3 personalization)"]
        P4["universal/industrial.py (Dedicated industrial LightGBM + shift/PF analytics)"]
        P5["universal/anomaly.py & optimization.py (Data-quality vs operational + flat/TOU tariff rules)"]
    end

    subgraph PartB["3. Part B — Appliance Intelligence (1-Min Residential NILM)"]
        N1["nilm/preprocessing.py (Resolution guard <=60s, 120m leakage gap, causal 60m window)"]
        N2["nilm/models.py (CPU PyTorch CausalSeq2PointCNN vs Empirical Baseline)"]
        N3["nilm/estimation.py & personalization.py (Conservation clamp, unallocated residual, events)"]
    end

    subgraph Persistence["4. Persistence & Integrity"]
        PG["PostgreSQL 16 (docker-compose.yml + Alembic 0001/0002 — 23 tables)"]
        H1["Preserved Legacy BDG2 Artifacts (data/, model/artifacts/) — Hash Verified"]
    end

    subgraph Interfaces["5. FastAPI Backend & Frontends"]
        API["FastAPI (api/main.py + api/realtime_routes.py + api/v1_routes.py + api/nilm_routes.py)"]
        UI["React + Vite + TypeScript UI (frontend/) — 11 Pages"]
        ST["Preserved Streamlit Reference (dashboard/app.py)"]
    end

    Sources --> PartA
    D2 --> PartB
    M1 --> PartB
    PartA --> PG
    PartB --> PG
    H1 --> API
    PG --> API
    API --> UI
    API --> ST
```

## Key Architectural Guarantees

1. **No Fake Data & Explicit Provenance:** Synthetic/placeholder sample data and silent sample fallbacks are removed. Persisted rows explicitly track `real_historical`, `real_live`, `replay`, or `test_data`. NILM predictions always set `is_measured = false`.
2. **Leakage Prevention & Temporal Discipline:** Chronological train/validation/test splits enforce `192h` boundary gaps for Part A hourly forecasting and `120m` boundary gaps for Part B 1-minute NILM (`causal_lookahead_minutes = 0`).
3. **Fail-Closed Database & Security:** `/api/v1/*` routes enforce multi-org isolation via `organization_id` (`403` cross-org denial), PBKDF2-SHA256 passwords, HS256 JWTs, SHA-256 org-scoped API keys, and return `503 PostgreSQL unavailable` when PostgreSQL is unreachable without substituting SQLite.
4. **Scientific Applicability Boundaries:** Residential 1-minute NILM explicitly rejects coarse telemetry (`>60s`, `422 INSUFFICIENT_RESOLUTION`) and non-residential facilities (`422 DOMAIN_INCOMPATIBLE`).
5. **Backward Compatibility:** Preserved Member 1 artifacts (`data/clean.csv`, `data/forecast.csv`, `data/metrics.json`, `model/artifacts/{model.txt,evaluation_model.txt}`) and legacy routes (`/buildings`, `/forecast`, `/metrics`, `/recommendations`, `/summary`, `/realtime/*`) remain unchanged and hash-verified.
