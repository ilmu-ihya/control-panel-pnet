"""
PNETLab Unified Master Controller
Mengintegrasikan SSH, REST API, Database MySQL, dan Lab Parser
Menjadi fondasi utama untuk membangun aplikasi kontrol PNETLab
"""
from typing import Dict, List, Any, Optional
from config import PNET_HOST, PNET_SSH_PORT, PNET_SSH_USER, PNET_SSH_PASS, PNET_API_TOKEN, LABS_DIR
from pnet_ssh import PnetSSH
from pnet_db import PnetDB
from pnet_api import PnetAPI
from pnet_lab_parser import LabParser
from pnet_user_manager import PnetUserManager

class PnetController:
    def __init__(self):
        self.ssh = PnetSSH()
        self.db = PnetDB(self.ssh)
        self.api = PnetAPI()
        self.lab_parser = LabParser()
        self.user_manager = PnetUserManager(self.ssh)
        self._initialized = False

    def initialize(self) -> bool:
        """Memastikan koneksi SSH dan otentikasi REST API siap digunakan"""
        # 1. Pastikan token master aktif di database
        success = self.db.ensure_api_token(PNET_API_TOKEN, "admin")
        self._initialized = success
        return success

    def get_dashboard_summary(self) -> Dict[str, Any]:
        """Mengambil rangkuman lengkap status server, lab, dan user"""
        if not self._initialized:
            self.initialize()

        metrics = self.ssh.get_system_metrics()
        users = self.db.get_users()
        labs = self.list_all_labs()

        active_students = [u for u in users if u.get("role") == "2"]
        teachers = [u for u in users if u.get("role") == "1"]
        admins = [u for u in users if u.get("role") == "0"]

        return {
            "host": PNET_HOST,
            "status": "ONLINE",
            "metrics": metrics,
            "counts": {
                "total_users": len(users),
                "admins": len(admins),
                "teachers": len(teachers),
                "students": len(active_students),
                "total_labs": len(labs)
            },
            "labs": labs,
            "users": users
        }

    def list_all_labs(self) -> List[Dict[str, Any]]:
        """Mencari semua file lab (.unl) di direktori PNETLab secara rekursif"""
        cmd = f"find {LABS_DIR} -name '*.unl' -printf '%P\\n'"
        res = self.ssh.exec(cmd)
        if not res["success"]:
            return []

        lab_files = [line.strip() for line in res["stdout"].split("\n") if line.strip()]
        result = []
        for rel_path in sorted(lab_files):
            folder = ""
            name = rel_path
            if "/" in rel_path:
                parts = rel_path.rsplit("/", 1)
                folder = parts[0]
                name = parts[1]
            
            result.append({
                "relative_path": rel_path,
                "full_path": f"{LABS_DIR}/{rel_path}",
                "folder": folder,
                "filename": name,
                "lab_name": name.replace(".unl", "")
            })
        return result

    def get_lab_details(self, relative_lab_path: str) -> Dict[str, Any]:
        """Membaca detail topologi dari file .unl pada PNETLab"""
        full_path = f"{LABS_DIR}/{relative_lab_path.strip('/')}"
        res = self.ssh.exec(f"cat '{full_path}'")
        if not res["success"]:
            raise FileNotFoundError(f"File lab tidak ditemukan: {full_path}")

        parsed = self.lab_parser.parse_string(res["stdout"])
        parsed["file_path"] = full_path
        parsed["relative_path"] = relative_lab_path
        return parsed

    def get_running_nodes_processes(self) -> List[Dict[str, Any]]:
        """Melihat semua proses QEMU/IOL/Dynamips/Docker yang sedang berjalan di PNETLab"""
        cmd = "ps -eo pid,user,%cpu,%mem,args | grep -E 'qemu-system|iol|dynamips|docker' | grep -v grep"
        res = self.ssh.exec(cmd)
        if not res["success"] or not res["stdout"]:
            return []

        running = []
        for line in res["stdout"].split("\n"):
            parts = line.strip().split(maxsplit=4)
            if len(parts) >= 5:
                running.append({
                    "pid": parts[0],
                    "user": parts[1],
                    "cpu_percent": parts[2],
                    "mem_percent": parts[3],
                    "command": parts[4][:120] + "..." if len(parts[4]) > 120 else parts[4]
                })
        return running

    def execute_pnet_command(self, cmd: str) -> dict:
        """Menjalankan perintah arbitrer di PNETLab host"""
        return self.ssh.exec(cmd)

    def close(self):
        self.ssh.close()

