# ENERGIX AI — Staging Deployment Guide

## 1. Prerequisites
- Docker Engine (`29.10+`) & Docker Compose (`v5+`)
- Optional host canonical archive `data/processed/canonical_hourly.csv.gz` (`14.90 MB`) for Historical Dataset Importer endpoints
- Uncommitted `.env.staging` file (never commit `.env` or `.env.staging`)

## 2. Environment Configuration (`.env.staging`)
Generate strong staging secrets locally:
```powershell
POSTGRES_USER=energix_stg
POSTGRES_PASSWORD=<generate-strong-random-password>
POSTGRES_DB=energix_staging
ENERGIX_ENV=production
ENERGIX_JWT_SECRET=<generate-strong-random-secret-32-plus-chars>
ENERGIX_API_KEY=<generate-strong-random-api-key>
ENERGIX_ENABLE_LIVE_INGESTION=true
ENERGIX_ENABLE_REPLAY=true
ENERGIX_SCHEDULER_ENABLED=true
ENERGIX_LOCAL_DEV_OVERRIDE=false
ENERGIX_ALLOWED_ORIGINS=https://localhost:8443,https://127.0.0.1:8443
ENERGIX_AUTH_RATE_LIMIT_PER_MIN=120
GOOGLE_GEOCODING_API_KEY=
ENERGIX_GEOCODE_RATE_LIMIT_PER_MIN=30
VITE_API_BASE_URL=/
STAGING_SITE_ADDRESS=https://localhost:8443, https://127.0.0.1:8443
STAGING_TLS_MODE=internal
```

## 3. Build, Start, Health & Logs
```powershell
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d --build --wait
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```
- Staging HTTPS entry point: `https://localhost:8443/` (uses Caddy `tls internal` self-signed cert locally).
- Health checks:
  - Postgres: `pg_isready` inside internal bridge network.
  - Backend: `curl -fsS http://127.0.0.1:8000/api/v1/health/db` (`alembic current`: `0004_v4_workflows_reports (head)`).
  - Frontend: `wget -q -O /dev/null http://127.0.0.1:8080/`.

## 4. Cloud VPS / Public HTTPS Promotion Notes
- On a public Linux VPS (`>= 2 GB RAM` recommended; `4 GB` comfortable; Hetzner `CAX11` ~€5.99/mo + IPv4 or DigitalOcean 2 GB `$12/mo`), point a DNS `A` record to the host, set `STAGING_SITE_ADDRESS=https://staging.yourdomain.com`, set `STAGING_TLS_MODE=` (empty so Caddy uses Let's Encrypt ACME), expose ports `80/443`, and update `ENERGIX_ALLOWED_ORIGINS`.
- Render Free (`512 MB RAM`, 15-min spin-down, 30-day free Postgres expiration) is **not recommended** due to `~371 MiB` baseline backend memory footprint under PyTorch + LightGBM + XGBoost.

## 5. Google Geocoding Key Setup (Google Cloud Console)
1. Create/select a Google Cloud project and attach billing if required.
2. Enable **Geocoding API**.
3. Create a dedicated API key with **API restrictions -> Geocoding API only**.
4. Apply **Application restrictions -> IP addresses** matching deployed backend egress IP(s).
5. Set API quota caps and billing budget alerts, then set `GOOGLE_GEOCODING_API_KEY` only in server environment secrets (never `.env.example`, never frontend `VITE_*` vars, and never paste secrets into chat).
