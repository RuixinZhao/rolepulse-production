#!/usr/bin/env bash
# Code-only rollback is safe only when Alembic revisions are unchanged.
set -Eeuo pipefail
old="$(readlink -f /opt/rolepulse/previous)"
current="$(readlink -f /opt/rolepulse/current)"
[[ -d "$old/backend/migrations" && -d "$current/backend/migrations" ]] || { echo 'Missing release'; exit 1; }
diff -qr "$old/backend/migrations" "$current/backend/migrations" >/dev/null || { echo 'Schema files differ: use the documented database restore procedure'; exit 1; }
export RELEASE_ID="$(basename "$old")"
compose=(docker compose --env-file /opt/rolepulse/shared/compose.env -f "$old/deploy/compose.yml")
exec 8>/run/lock/rolepulse-deploy.lock
flock -n 8 || exit 1
bash "$current/deploy/backup.sh"
"${compose[@]}" up -d --no-build --wait --wait-timeout 240
curl --fail --silent --max-time 20 http://127.0.0.1:5172/api/v1/health >/dev/null
ln -sfn "$old" /opt/rolepulse/current
ln -sfn "$current" /opt/rolepulse/previous
echo "Rolled back code to $RELEASE_ID; runtime data was retained"
