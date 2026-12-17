#!/usr/bin/env bash
set -euo pipefail

# Chay script nay trong thu muc linux/ tren Raspberry Pi de cai va bat systemd service.

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="water_sensor.service"
SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME"
SERVICE_USER="${WATER_SERVICE_USER:-${SUDO_USER:-$(id -un)}}"

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    SERVICE_USER="$(id -un)"
fi
SERVICE_GROUP="$(id -gn "$SERVICE_USER")"
VENV_DIR="$SOURCE_DIR/venv"

if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || {
        echo "python3 and python3-venv are required." >&2
        exit 1
    }
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends python3 python3-venv ca-certificates
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    python3 -m venv "$VENV_DIR"
fi
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -r "$SOURCE_DIR/requirements.txt"

# Cap quyen doc cong RS485 (/dev/ttyUSB*, /dev/ttyACM*)
if getent group dialout >/dev/null 2>&1; then
    sudo usermod -aG dialout "$SERVICE_USER" || true
fi

SERVICE_TMP="$(mktemp)"
trap 'rm -f "$SERVICE_TMP"' EXIT
cat > "$SERVICE_TMP" <<EOF
[Unit]
Description=Aitogy RS485 Sensor Telemetry Service
After=network-online.target
Wants=network-online.target

[Service]
User=$SERVICE_USER
Group=$SERVICE_GROUP
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-/etc/water_sensor.env
WorkingDirectory=$SOURCE_DIR
ExecStart=$VENV_DIR/bin/python $SOURCE_DIR/water_sensor.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo install -m 0644 "$SERVICE_TMP" "$SERVICE_FILE"
rm -f "$SERVICE_TMP"
trap - EXIT

sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"
sudo systemctl restart "$SERVICE_NAME"

echo "Water sensor service is ready."
sudo systemctl --no-pager --full status "$SERVICE_NAME" || true
