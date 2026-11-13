#!/usr/bin/env bash
# Run on the server with sudo. Consistent backup briefly stops app writes.
set -Eeuo pipefail
umask 077
exec 9>/run/lock/rolepulse-backup.lock
flock -n 9 || { echo 'Another backup is running'; exit 1; }
release="$(readlink -f /opt/rolepulse/current)"
[[ -f "$release/deploy/compose.yml" ]] || { echo 'No active release'; exit 1; }
export RELEASE_ID="$(basename "$release")"
compose=(docker compose --env-file /opt/rolepulse/shared/compose.env -f "$release/deploy/compose.yml")
stamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
dest="/var/backups/rolepulse/$stamp"
mkdir -p "$dest"
chmod 700 "$dest"
available="$(df -Pk /var/backups/rolepulse | awk 'NR==2 {print $4}')"
(( available > 5242880 )) || { echo 'Less than 5 GiB free; backup stopped'; exit 1; }
mapfile -t running < <("${compose[@]}" ps --status running --services | grep -E '^(frontend|backend|neo4j)$' || true)
resume_services() {
  if ((${#running[@]})); then "${compose[@]}" start "${running[@]}"; fi
}
trap resume_services EXIT
if ((${#running[@]})); then "${compose[@]}" stop -t 120 "${running[@]}"; fi
"${compose[@]}" exec -T postgres pg_dump -U jobgraph -d jobgraph_kg -Fc > "$dest/postgres.dump"
"${compose[@]}" exec -T postgres pg_restore --list < "$dest/postgres.dump" > "$dest/postgres.contents"
tar -C /opt/rolepulse/shared -czf "$dest/runtime.tar.gz" --exclude='postgres' .
cp "$release/RELEASE.json" "$dest/RELEASE.json"
# Include gateway and TLS renewal material, readable only by root.
tar -czf "$dest/web-config.tar.gz" /etc/nginx /etc/letsencrypt 2>"$dest/web-config.log"
(cd "$dest" && sha256sum postgres.dump runtime.tar.gz web-config.tar.gz RELEASE.json > SHA256SUMS)
touch "$dest/COMPLETE"
ln -sfn "$dest" /var/backups/rolepulse/latest
echo "Backup complete: $dest"
# Only complete backups created by this script are eligible for retention.
# Keep the initial baseline plus the newest 14 complete backups.
python3 - <<'PY'
from pathlib import Path
import shutil
root=Path('/var/backups/rolepulse')
items=sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and (p/'COMPLETE').is_file())
for p in items[1:-14]:
    shutil.rmtree(p)
PY
