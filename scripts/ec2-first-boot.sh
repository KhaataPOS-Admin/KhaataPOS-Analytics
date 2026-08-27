#!/usr/bin/env bash
# First boot on a fresh Ubuntu 24.04 EC2 (Mumbai). Run as ubuntu/root.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash scripts/ec2-first-boot.sh"
  exit 1
fi

apt-get update -y
apt-get install -y ca-certificates curl git ufw

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod 644 /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl enable --now docker

ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
# Superset stays closed to the world; use SSH tunnel (recommended).
# If you later add nginx + your office IP, open 443 instead of 8088.
ufw --force enable

usermod -aG docker ubuntu || true

echo
echo "Docker installed. Log out and SSH back in, then:"
echo "  cd ~/KhaataPOS-Analytics"
echo "  cp .env.example .env && nano .env"
echo "  docker compose up -d --build"
