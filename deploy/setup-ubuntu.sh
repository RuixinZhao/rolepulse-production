#!/usr/bin/env bash
set -euo pipefail
[[ ! -e /opt/rolepulse/current ]] || { echo "This is a fresh-host installer; current release exists"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=a
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]]
[[ "$(dpkg --print-architecture)" == amd64 ]]
apt-get -o DPkg::Lock::Timeout=180 update
apt-get -o DPkg::Lock::Timeout=180 install -y ca-certificates curl git git-lfs python3 openssl nginx certbot apache2-utils rsync
install -m 0755 -d /etc/apt/keyrings
curl --retry 3 --connect-timeout 20 --max-time 120 -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<'REPO'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
REPO
apt-get -o DPkg::Lock::Timeout=180 update
apt-get -o DPkg::Lock::Timeout=180 install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
install -d -m 0755 /etc/docker
python3 - <<'PY'
import json
from pathlib import Path
p=Path('/etc/docker/daemon.json')
if p.exists():
    raise SystemExit('Existing daemon.json found; review before changing Docker configuration')
p.write_text(json.dumps({'log-driver':'local','log-opts':{'max-size':'10m','max-file':'3'}},indent=2)+'\n')
PY
systemctl enable docker nginx
systemctl restart docker
cat > /etc/nginx/sites-available/default <<'NGINX'
server {
    listen 127.0.0.1:80 default_server;
    server_name localhost;
    access_log /var/log/nginx/rolepulse-readiness-access.log;
    location / {
        default_type text/plain;
        return 200 "RolePulse base environment ready; application is not deployed yet.\n";
    }
}
NGINX
nginx -t
systemctl restart nginx
install -d -m 0750 -o ubuntu -g ubuntu /opt/rolepulse
install -d -m 0700 /var/backups/rolepulse
sudo -u ubuntu git lfs install
printf '\nBase environment installation completed.\n'
docker --version
docker compose version
git --version
git lfs version
nginx -v
systemctl is-active docker nginx
curl -fsS http://127.0.0.1/
