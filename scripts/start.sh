#!/usr/bin/env sh
set -eu

environment=$(printf '%s' "${ENVIRONMENT:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
if [ "$environment" = "staging" ]; then
  if [ "${RUN_MIGRATIONS_ON_START:-false}" = "true" ] || [ "${UVICORN_WORKERS:-1}" != "1" ]; then
    echo "Staging requires a separate migration job and one application worker." >&2
    exit 1
  fi
fi

if [ "${RUN_MIGRATIONS_ON_START:-false}" = "true" ]; then
  echo "Running Alembic database migrations..."
  python -m alembic upgrade head
fi

# Align Uvicorn forwarded-header trust with application proxy policy (CP4-02)
if [ "${TRUST_ALL_PROXIES:-false}" = "true" ]; then
  FORWARDED_IPS="*"
else
  FORWARDED_IPS="${TRUSTED_PROXY_IPS-127.0.0.1}"
fi

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --workers "${UVICORN_WORKERS:-1}" \
  --proxy-headers \
  --forwarded-allow-ips="${FORWARDED_IPS}"
