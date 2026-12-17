# ENERGIX AI — Staging Security Audit & Controls

## 1. Security Findings & Resolutions

| Severity | Finding | Resolution / Status |
|---|---|---|
| **P0 (Critical)** | Real `GOOGLE_GEOCODING_API_KEY` present in committed [.env.example](file:///c:/Users/deeks/Downloads/ATME_Project/.env.example#L47) (`origin/main` `42e1bb4` / `669f976`) and pasted into chat | **FIXED ON DISK & STAGING (`ROTATE KEY REQUIRED`)**: Cleared key from `.env.example` (`GOOGLE_GEOCODING_API_KEY=`) and local `.env.staging`; upstream live test already received `REQUEST_DENIED`. Owner must revoke & regenerate key in Google Cloud Console (and optionally scrub Git history before public release). |
| **P0 (Critical)** | FastAPI `0.168.1` default `Depends(get_pg_session)` (`scope="request"`) executed `session.commit()` *after* returning `HTTP 200`, causing `ForeignKeyViolation` (`buildings_organization_id_fkey`) and Caddy `502` on rapid `register -> building -> meter` calls | **FIXED (`VERIFIED`)**: Switched all 49 `get_pg_session` route/auth dependencies in `api/v1_routes.py` & `api/nilm_routes.py` to `Depends(get_pg_session, scope="function")` + added `test_pg_session_dependencies_commit_before_response`. |
| **P1 (High)** | `staging_entrypoint.sh` production guard required `>= 32`-char non-placeholder `ENERGIX_JWT_SECRET`; `docker-compose.yml` dev DB bound `0.0.0.0:5432` | **FIXED IN STAGING (`VERIFIED`)**: `staging_entrypoint.sh` aborts boot if `ENERGIX_ENV=production` has weak/placeholder secret; `postgres_staging` exposes `5432` on private `energix_internal` network only; all app containers run non-root (`10001`, `101`) with `no-new-privileges:true`. |
| **P2 (Medium)** | `universal/connectors.py` `_validate_endpoint_host()` blocks literal link-local IPs (`169.254.169.254` -> HTTP `400` verified) but does not resolve DNS hostnames before `probe_gateway` TCP/HTTP connect (existing tests require `127.0.0.1` loopback test support) | **DOCUMENTED (`PENDING` owner approval outside Phase 8 infra scope)**: Recommend DNS-resolution check blocking link-local/metadata IPs in production mode. |

## 2. Verified Staging Security Controls
- **TLS & Browser Security Headers (Caddy HTTPS):** `TLSv1.3` (`TLS_AES_128_GCM_SHA256`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy: geolocation=(self)`.
- **CORS (`api/main.py`):** Allows `https://localhost:8443` explicitly; rejects untrusted `https://evil.example` (`Access-Control-Allow-Origin: None`).
- **Tenant Isolation (IDOR) & Auth Revocation:** Cross-org `GET /api/v1/buildings/{bid}` returned `403`; `POST /api/v1/auth/logout` immediately revoked JWT (`GET /api/v1/auth/me` returned `401`).
- **Input & Log Redaction:** Invalid NaN CSV upload rejected (`400`); `/api/v1/location/reverse-geocode` `422` omitted raw coordinate `"input"` values; backend container logs contained `0` API keys and `0` coordinates (`LOG_SECRET_HIT: False`, `LOG_COORD_HIT: False`).
- **Single-Worker Rate Limiting:** Endpoint rate limiting (`_AUTH_BUCKETS` in `api/v1_routes.py`) is stored in process memory, so deployments must run Uvicorn with `--workers 1` (enforced in `scripts/staging_entrypoint.sh`) unless replaced with a shared external store such as Redis.
- **Disclaimer:** Checks represent engineering verification on staging, not an external penetration test or formal compliance certification.
