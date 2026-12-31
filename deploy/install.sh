#!/bin/bash
set -eu

APP_DIR=/opt/aucryptstar

sudo apt-get update
sudo apt-get install -y python3 python3-venv

if ! id aucryptstar >/dev/null 2>&1; then
    sudo useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin aucryptstar
fi

sudo install -d -o aucryptstar -g aucryptstar "$APP_DIR"
sudo rsync -a --delete \
    --exclude='.git/' \
    --exclude='.venv/' \
    --exclude='.env' \
    --exclude='upload/' \
    --exclude='__pycache__/' \
    --exclude='*.pyc' \
    "$APP_DIR/upload/" "$APP_DIR/"
sudo chown -R aucryptstar:aucryptstar "$APP_DIR"

sudo -u aucryptstar python3 -m venv "$APP_DIR/.venv"
sudo -u aucryptstar "$APP_DIR/.venv/bin/pip" install --upgrade pip
sudo -u aucryptstar "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/.env" ]; then
    sudo install -o aucryptstar -g aucryptstar -m 600 \
        "$APP_DIR/.env.example" "$APP_DIR/.env"
fi

sudo install -o root -g root -m 644 \
    "$APP_DIR/deploy/aucryptstar.service" /etc/systemd/system/aucryptstar.service
sudo systemctl daemon-reload
sudo systemctl enable --now aucryptstar.service

sudo systemctl --no-pager --full status aucryptstar.service
