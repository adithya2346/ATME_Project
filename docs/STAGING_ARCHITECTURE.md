# ENERGIX AI — Staging Architecture

## 1. Containerized Staging Topology

The local staging stack runs completely isolated under Docker Compose project `energix-staging` (`docker-compose.staging.yml`):

```mermaid
flowchart LR
  Browser["Browser (HTTPS https://localhost:8443)"] --> Caddy["caddy:2-alpine (TLS Proxy + Security Headers)"]
  Caddy -->|/api/* /buildings* /forecast* /recommendations* /metrics* /status* /replay/* /docs*| Backend["backend (Python 3.11 FastAPI + Uvicorn --workers 1, uid 10001)"]
  Caddy -->|/* Static SPA + Assets| Frontend["frontend (Nginx 1.27 Unprivileged, uid 101)"]
  Backend --> PG["postgres_staging (postgres:16-alpine, internal bridge network only)"]
  Backend -->|Mounted Read/Write| VolPers["Volume: energix_staging_personalized"]
  Backend -->|Mounted Read/Write| VolRun["Volume: energix_staging_runtime"]
  Backend -->|Mounted Read-Only| HostData["Host Bind: ./data/processed (canonical_hourly.csv.gz)"]
  Browser -.->|2-dec Coords HTTPS GET (Explicit Consent Only)| OpenMeteo["Open-Meteo /v1/forecast"]
  Backend -.->|Server-Side HTTPS (Optional Key)| GoogleGeo["Google Geocoding API"]
```

## 2. Deployment Dependency Map

| Layer | Implementation & Constraint | Persistence / Config Requirement |
|---|---|---|
| **Reverse Proxy (`Caddyfile.staging`)** | Caddy v2 terminating TLS (`internal` for local staging; ACME automatic when `STAGING_SITE_ADDRESS` is a public DNS domain) | `energix_staging_caddy_data`, `energix_staging_caddy_config`; injects `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy: geolocation=(self)` |
| **Frontend (`frontend/Dockerfile`, `nginx.conf`)** | Non-root `nginx:1.27-alpine` (`uid 101`) serving Vite production bundle built with `VITE_API_BASE_URL=/` (same-origin) | Stateless |
| **Backend (`Dockerfile.backend`, `scripts/staging_entrypoint.sh`)** | Non-root `python:3.11-slim` (`uid 10001`) with `libgomp1` and pinned dependencies via `requirements.txt`; runs `alembic upgrade head` on startup and Uvicorn `--workers 1` (`DayAheadScheduler` & in-memory rate limiters require single worker) | `ENERGIX_ENV=production`, `ENERGIX_JWT_SECRET` (`>= 32` chars), `ENERGIX_DATABASE_URL`, `ENERGIX_API_KEY`, `ENERGIX_ALLOWED_ORIGINS`, optional `GOOGLE_GEOCODING_API_KEY` |
| **PostgreSQL (`postgres_staging`)** | PostgreSQL 16 Alpine, **no host `5432` port published** (bridge network `energix_internal` only) | Volume `energix_staging_pgdata` (`0004_v4_workflows_reports`) |
| **ML Artifacts & Datasets** | Committed `model/artifacts/`, `universal/artifacts/`, `nilm/artifacts/`, `data/*.csv`, `data/registry/*.json` baked into backend image | Writable `energix_staging_personalized` (`universal/artifacts/personalized`), `energix_staging_runtime` (`runtime/`), and optional read-only `./data/processed` mount (`canonical_hourly.csv.gz`, `14.90 MB`) |
| **WebSockets** | Not implemented (`0` WebSocket endpoints in codebase); all telemetry/UI communication uses HTTP/HTTPS REST | N/A |
