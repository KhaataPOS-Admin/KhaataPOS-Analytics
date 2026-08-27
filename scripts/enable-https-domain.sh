#!/usr/bin/env bash
# Point analytics.khaatapos.com at this EC2, then run:
#   sudo bash scripts/enable-https-domain.sh
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash scripts/enable-https-domain.sh"
  exit 1
fi

DOMAIN="${ANALYTICS_DOMAIN:-analytics.khaatapos.com}"
EMAIL="${ANALYTICS_TLS_EMAIL:-admin@khaatapos.com}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE_SRC="$ROOT/nginx/analytics.khaatapos.com.conf"

apt-get update -y
apt-get install -y nginx certbot python3-certbot-nginx

install -m 0644 "$SITE_SRC" "/etc/nginx/sites-available/${DOMAIN}.conf"
ln -sfn "/etc/nginx/sites-available/${DOMAIN}.conf" "/etc/nginx/sites-enabled/${DOMAIN}.conf"
rm -f /etc/nginx/sites-enabled/default

nginx -t
systemctl enable --now nginx
systemctl reload nginx

ufw allow 'Nginx Full' || true
ufw allow 80/tcp || true
ufw allow 443/tcp || true

certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$EMAIL" --redirect

echo
echo "HTTPS ready: https://${DOMAIN}"
echo "Log in with SUPERSET_ADMIN_USERNAME / SUPERSET_ADMIN_PASSWORD from .env"
