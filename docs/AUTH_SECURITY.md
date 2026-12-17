# Authentication & Session Security Design (Stage 1 / F-01)

## Transport Separation
- **Browser Sessions (React UI):** Authenticate via `POST /api/v1/auth/login` or `POST /api/v1/auth/register` with header `X-Auth-Transport: cookie`. The server omits `access_token` from the JSON response body so no bearer JWT ever enters browser JS state, `localStorage`, or `sessionStorage`. On app mount, legacy `energix_session` storage keys are scrubbed cleanly and active sessions are restored via `GET /api/v1/auth/me` using browser credentials (`credentials: "include"`).
- **Non-Browser Consumers (API / CLI / Pytest / Streamlit):** Omit `X-Auth-Transport: cookie` and authenticate with `Authorization: Bearer <jwt>` or `X-API-Key` without regression.

## Cookie & CSRF Controls
- **Session Cookie (`energix_session`):** `HttpOnly=True`, `SameSite=Lax`, `Path=/`, `Max-Age=14400` (4h matching JWT `exp`). `Secure=True` by default (`ENERGIX_ENV=production` or HTTPS / `X-Forwarded-Proto: https`), with an explicit non-production dev-only HTTP exception strictly for loopback hosts (`127.0.0.1`, `localhost`, `::1`, `testserver`).
- **Double-Submit CSRF (`energix_csrf`):** Rotated on every `/auth/login` and `/auth/register` (mitigates session fixation), `SameSite=Lax`, `HttpOnly=False`. Every state-changing request (`POST`, `PUT`, `PATCH`, `DELETE`) authenticated via `cookie_jwt` requires constant-time (`hmac.compare_digest`) validation of `X-CSRF-Token` against the `energix_csrf` cookie, rejecting missing or mismatched headers with `403 Forbidden`.
- **Logout & Revocation:** `POST /api/v1/auth/logout` stores the JWT `jti` SHA-256 hash in PostgreSQL `revoked_tokens` AND deletes both `energix_session` and `energix_csrf` cookies so replayed cookies fail `401 Unauthorized`.

## Same-Origin & CORS Boundaries
- **Development Proxy:** `frontend/vite.config.ts` forwards `/api` and legacy API routes to `http://127.0.0.1:8000` same-origin over port `5173`; `API_BASE_URL` defaults to `""`.
- **Production / Staging:** Caddy (`Caddyfile.staging`) terminates TLS and proxies `/api/*` and backend routes on the same origin.
- **CORS (`api/main.py`):** Uses `allow_credentials=True` strictly with an explicit origin allowlist (`_configured_cors_origins()`, never `*`) and explicit header allowlist (`Content-Type`, `Authorization`, `X-API-Key`, `X-CSRF-Token`, `X-Auth-Transport`).
