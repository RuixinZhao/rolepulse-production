#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
LOCAL_BACKEND_ENV="${ROLEPULSE_LOCAL_BACKEND_ENV:-$ROOT_DIR/backend/.env}"

# Reuse only the local Spark credentials when they are available.  The
# backend .env is git-ignored and excluded from the distributable archive, so
# API secrets never need to be copied into quickstart/.env.quickstart.
load_local_spark_value() {
  variable_name="$1"
  value="$(sed -n "s/^${variable_name}=//p" "$LOCAL_BACKEND_ENV" | tail -n 1)"
  if [ -n "$value" ]; then
    case "$value" in
      \"*\") value="${value#\"}"; value="${value%\"}" ;;
      \'*\') value="${value#\'}"; value="${value%\'}" ;;
    esac
    export "$variable_name=$value"
  fi
}

if [ -f "$LOCAL_BACKEND_ENV" ]; then
  for variable_name in \
    SPARK_TRANSPORT \
    SPARK_API_BASE_URL \
    SPARK_API_PASSWORD \
    SPARK_MODEL \
    SPARK_APP_ID \
    SPARK_API_KEY \
    SPARK_API_SECRET
  do
    load_local_spark_value "$variable_name"
  done
  echo "Local Spark configuration detected; enabling AI learning guides."
fi

docker compose \
  --env-file "$ROOT_DIR/quickstart/.env.quickstart" \
  -f "$ROOT_DIR/quickstart/docker-compose.quickstart.yml" \
  up -d --build

echo
echo "RolePulse quickstart is starting."
echo "Frontend: http://localhost:55173"
echo "Backend:  http://localhost:55172/api/v1/health"
