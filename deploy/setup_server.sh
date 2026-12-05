#!/usr/bin/env bash
# One-time server setup for the web demo (Ubuntu, run as the `ubuntu` user with sudo).
# Usage: bash setup_server.sh <branch> <domain>
# The data pack is not in git: copy it to $APP_DIR/data/uzspace_ch1_sardoba_flood_pack/ separately.
set -euo pipefail

BRANCH="${1:-feature/demo-app}"
DOMAIN="${2:-uzspace.raxel.uz}"
REPO="https://github.com/zfroff/UzSpace---Flood-Impact-Analysis.git"
APP_DIR=/opt/uzspace

sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv python3-dev git nginx certbot python3-certbot-nginx

# 2 GB swap: the box has 2 GB RAM and pip builds / raster reads can spike
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi

sudo mkdir -p "$APP_DIR" && sudo chown "$USER:$USER" "$APP_DIR"
if [ ! -d "$APP_DIR/.git" ]; then
  git clone --branch "$BRANCH" "$REPO" "$APP_DIR"
fi
cd "$APP_DIR"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
mkdir -p data

# systemd: the app and the auto-update timer
sed "s|__BRANCH__|$BRANCH|g" deploy/uzspace-update.service | sudo tee /etc/systemd/system/uzspace-update.service >/dev/null
sudo cp deploy/uzspace-app.service deploy/uzspace-update.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now uzspace-app.service uzspace-update.timer

# nginx reverse proxy (Streamlit needs websockets)
sed "s|__DOMAIN__|$DOMAIN|g" deploy/nginx.conf | sudo tee /etc/nginx/sites-available/uzspace >/dev/null
sudo ln -sf /etc/nginx/sites-available/uzspace /etc/nginx/sites-enabled/uzspace
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

# HTTPS (no e-mail registered on purpose)
sudo certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect || \
  echo "certbot failed: check that ports 80/443 are open and DNS points here; the site still works on http"

echo "Done: http(s)://$DOMAIN"
