#!/bin/sh
set -eu

if [ -z "${ENERGIX_DATABASE_URL:-}" ]; then
  echo "ERROR: ENERGIX_DATABASE_URL is not configured." >&2
  exit 1
fi

if [ "${ENERGIX_ENV:-development}" = "production" ]; then
  JWT_LEN=$(printf '%s' "${ENERGIX_JWT_SECRET:-}" | wc -c | tr -d ' ')
  if [ "$JWT_LEN" -lt 32 ] || echo "${ENERGIX_JWT_SECRET:-}" | grep -q "replace-with-strong-random"; then
    echo "ERROR: ENERGIX_JWT_SECRET must be a strong non-placeholder secret (>= 32 chars) in production mode." >&2
    exit 1
  fi
fi

FORWARDED_ALLOW="${FORWARDED_ALLOW_IPS:-172.28.42.10,127.0.0.1}"
if [ "$FORWARDED_ALLOW" = "*" ]; then
  echo "ERROR: Wildcard FORWARDED_ALLOW_IPS=* is forbidden; trust Caddy only." >&2
  exit 1
fi

echo "Running PostgreSQL migrations (alembic upgrade head)..."
python -m alembic upgrade head

# Single-worker deployment constraint: in-memory per-IP rate limiting (_AUTH_BUCKETS in api/v1_routes.py)
# and the in-process DayAheadScheduler are process-local; keep --workers 1 until backed by a shared store (Redis).
echo "Starting ENERGIX AI FastAPI backend (single-worker mode required for scheduler & in-memory rate limits)..."
exec python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW"
