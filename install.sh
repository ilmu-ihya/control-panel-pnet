#!/usr/bin/env bash
set -e

echo "============================================================"
echo "   PNETLab Control Panel & Orchestrator - Auto Installer"
echo "============================================================"

if [ "$(id -u)" -ne 0 ]; then
    echo "[ERROR] Script ini harus dijalankan sebagai root (gunakan: sudo bash install.sh)"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/pnet-controller"
SERVICE_FILE="/etc/systemd/system/pnet-controller.service"

if [ ! -d "/opt/unetlab" ]; then
    echo "[PERINGATAN] Direktori /opt/unetlab tidak ditemukan. Pastikan ini adalah server PNETLab / EVE-NG."
fi

echo "[1/5] Memeriksa Python 3 dan Flask..."
if ! command -v python3 >/dev/null 2>&1; then
    apt-get update -y
    apt-get install -y python3 python3-pip
fi

if ! python3 -c "import flask" >/dev/null 2>&1; then
    echo "      Menginstal Flask..."
    apt-get update -y || true
    apt-get install -y python3-flask || pip3 install flask
fi

if ! python3 -c "import flask" >/dev/null 2>&1; then
    echo "[ERROR] Gagal menginstal Flask. Silakan instal manual: pip3 install flask"
    exit 1
fi

echo "[2/5] Menyalin file aplikasi ke ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}/static"
cp "${SCRIPT_DIR}/server_app/app.py" "${INSTALL_DIR}/app.py"
cp "${SCRIPT_DIR}/server_app/session_manager.php" "${INSTALL_DIR}/session_manager.php"
cp -r "${SCRIPT_DIR}/server_app/static/." "${INSTALL_DIR}/static/"

chmod 755 "${INSTALL_DIR}/app.py"
chmod 755 "${INSTALL_DIR}/session_manager.php"

echo "[3/5] Memasang systemd service (pnet-controller)..."
cp "${SCRIPT_DIR}/server_app/pnet-controller.service" "${SERVICE_FILE}"
systemctl daemon-reload
systemctl enable pnet-controller
systemctl restart pnet-controller

echo "[4/5] Memeriksa firewall (port 14725)..."
if command -v ufw >/dev/null 2>&1; then
    if ufw status | grep -q "Status: active"; then
        ufw allow 14725/tcp || true
    fi
fi

echo "[5/5] Verifikasi status service..."
sleep 2
if systemctl is-active --quiet pnet-controller; then
    SERVER_IP=$(hostname -I | awk '{print $1}')
    echo ""
    echo "============================================================"
    echo "   INSTALASI BERHASIL! (Service Aktif)"
    echo "============================================================"
    echo "   URL Panel : http://${SERVER_IP:-<IP_SERVER>}:14725"
    echo "   Login     : Gunakan password Admin Web PNETLab Anda"
    echo "               (otomatis terhubung ke database pnetlab_db)"
    echo "============================================================"
    echo "   Cek log   : journalctl -u pnet-controller -f"
    echo "============================================================"
else
    echo "[ERROR] Service gagal berjalan. Cek log dengan: journalctl -u pnet-controller -n 50 --no-pager"
    exit 1
fi
