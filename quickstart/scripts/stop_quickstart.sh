#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"

docker compose \
  --env-file "$ROOT_DIR/quickstart/.env.quickstart" \
  -f "$ROOT_DIR/quickstart/docker-compose.quickstart.yml" \
  down
