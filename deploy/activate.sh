#!/usr/bin/env bash
# sudo bash /opt/rolepulse/releases/<release>/deploy/activate.sh <release>
set -Eeuo pipefail
umask 077
id="${1:?release ID required}"
[[ "$id" =~ ^[A-Za-z0-9._-]+$ ]] || exit 2
release="/opt/rolepulse/releases/$id"
[[ -f "$release/RELEASE.json" ]] || { echo 'Missing release manifest'; exit 2; }
exec 8>/run/lock/rolepulse-deploy.lock
flock -n 8 || { echo 'Another deployment is running'; exit 1; }
export RELEASE_ID="$id"
compose=(docker compose --env-file /opt/rolepulse/shared/compose.env -f "$release/deploy/compose.yml")
"${compose[@]}" config --quiet
# Build while the previous version keeps serving.
"${compose[@]}" build backend frontend
previous="$(readlink -f /opt/rolepulse/current || true)"
if [[ -n "$previous" && -f "$previous/deploy/compose.yml" ]]; then
  bash "$previous/deploy/backup.sh"
  ln -sfn "$previous" /opt/rolepulse/previous
  RELEASE_ID="$(basename "$previous")" docker compose --env-file /opt/rolepulse/shared/compose.env -f "$previous/deploy/compose.yml" stop -t 120 frontend backend
fi
# A failure here leaves the prior code and pre-update backup available;
# never blindly downgrade a changed schema or discard new data.
"${compose[@]}" run --rm --no-deps backend python -m alembic upgrade head
"${compose[@]}" up -d --no-build --wait --wait-timeout 240
curl --fail --silent --max-time 20 http://127.0.0.1:5172/api/v1/health >/dev/null
curl --fail --silent --max-time 20 http://127.0.0.1:5173/ >/dev/null
ln -sfn "$release" /opt/rolepulse/current
echo "Activated: $id"
