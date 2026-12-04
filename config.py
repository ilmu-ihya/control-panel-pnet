"""
PNETLab Control Configuration
Konfigurasi terpusat untuk koneksi dan operasional PNETLab Controller
"""
import os

# Konfigurasi Host PNETLab
PNET_HOST = os.getenv("PNET_HOST", "192.168.8.115")
PNET_SSH_PORT = int(os.getenv("PNET_SSH_PORT", "22"))
PNET_SSH_USER = os.getenv("PNET_SSH_USER", "root")
PNET_SSH_PASS = os.getenv("PNET_SSH_PASS", "root")

# Port Web native PNETLab
PNET_WEB_PORT = int(os.getenv("PNET_WEB_PORT", "80"))
PNET_API_BASE = f"http://{PNET_HOST}:{PNET_WEB_PORT}"

# Kredensial Admin Web PNETLab
PNET_WEB_USER = os.getenv("PNET_WEB_USER", "admin")
PNET_WEB_PASS = os.getenv("PNET_WEB_PASS", "pnetlab")

# Master token untuk otentikasi API PNETLab
PNET_API_TOKEN = os.getenv("PNET_API_TOKEN", "pnetlab_control_token_master")

# Database credentials (MySQL pada PNETLab)
PNET_DB_USER = os.getenv("PNET_DB_USER", "pnetlab")
PNET_DB_PASS = os.getenv("PNET_DB_PASS", "pnetlab")
PNET_DB_NAME = os.getenv("PNET_DB_NAME", "pnetlab_db")

# Path penting di PNETLab
LABS_DIR = os.getenv("LABS_DIR", "/opt/unetlab/labs")
ADDONS_DIR = os.getenv("ADDONS_DIR", "/opt/unetlab/addons")
TMP_DIR = os.getenv("TMP_DIR", "/opt/unetlab/tmp")
