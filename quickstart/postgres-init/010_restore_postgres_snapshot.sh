#!/bin/sh
set -eu

SNAPSHOT="/quickstart-data/postgres-jobgraph-kg.dump"

if [ ! -f "$SNAPSHOT" ]; then
  echo "RolePulse quickstart snapshot is missing: $SNAPSHOT" >&2
  exit 1
fi

if [ "$(head -c 5 "$SNAPSHOT")" != "PGDMP" ]; then
  echo "Snapshot is not a PostgreSQL dump. Run git lfs install && git lfs pull before starting Docker." >&2
  exit 1
fi

echo "Restoring RolePulse PostgreSQL snapshot into database ${POSTGRES_DB}..."
pg_restore \
  --exit-on-error \
  --single-transaction \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --no-owner \
  --no-acl \
  --role "$POSTGRES_USER" \
  "$SNAPSHOT"
echo "RolePulse PostgreSQL snapshot restored."
