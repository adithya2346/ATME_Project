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

echo "Starting ENERGIX AI FastAPI backend (single worker for in-process scheduler integrity)..."
exec python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW"
