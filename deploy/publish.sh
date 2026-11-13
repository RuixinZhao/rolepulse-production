#!/usr/bin/env bash
# Run locally from a clean clone, after tests and git push.
set -Eeuo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo"
[[ -z "$(git status --porcelain)" ]] || { echo 'Commit changes before publishing'; exit 1; }
key="${ROLEPULSE_SSH_KEY:-$HOME/Downloads/graph_hk.pem}"
target="${ROLEPULSE_SERVER:-ubuntu@43.161.198.94}"
sha="$(git rev-parse "${1:-HEAD}^{commit}")"
git fetch origin main
git merge-base --is-ancestor "$sha" origin/main || { echo 'Commit must be pushed to origin/main'; exit 1; }
id="$(date -u +%Y%m%dT%H%M%SZ)-${sha:0:12}"
archive="$(mktemp -t rolepulse-release).tar.gz"
trap 'rm -f "$archive"' EXIT
git archive --format=tar.gz -o "$archive" "$sha"
ssh_args=(-i "$key" -o IdentitiesOnly=yes -o ServerAliveInterval=15)
ssh "${ssh_args[@]}" "$target" "mkdir -p /opt/rolepulse/releases/$id"
scp "${ssh_args[@]}" "$archive" "$target:/opt/rolepulse/releases/$id/source.tar.gz"
ssh "${ssh_args[@]}" "$target" "tar -xzf /opt/rolepulse/releases/$id/source.tar.gz -C /opt/rolepulse/releases/$id && printf '%s\\n' '{\"commit\":\"$sha\",\"release\":\"$id\"}' > /opt/rolepulse/releases/$id/RELEASE.json && sudo bash /opt/rolepulse/releases/$id/deploy/activate.sh $id"
printf 'Published %s at https://rstar.ink\n' "$sha"
