"""
PNETLab Database Manager
Menangani query MySQL pnetlab_db melalui SSH Tunnel / command
"""
import json
from config import PNET_DB_USER, PNET_DB_PASS, PNET_DB_NAME, PNET_API_TOKEN
from pnet_ssh import PnetSSH

class PnetDB:
    def __init__(self, ssh: PnetSSH):
        self.ssh = ssh

    def query(self, sql: str) -> list:
        """Menjalankan query SQL dan mengembalikan hasil dalam format list of dicts"""
        # Escape double quotes or pass clean sql
        clean_sql = sql.replace('"', '\\"')
        cmd = f"mysql -u {PNET_DB_USER} -p{PNET_DB_PASS} {PNET_DB_NAME} -e \"{clean_sql}\" --batch --raw"
        res = self.ssh.exec(cmd)
        if not res["success"]:
            raise RuntimeError(f"Database query error: {res['stderr']}")

        lines = res["stdout"].strip().split("\n")
        if not lines or lines == ['']:
            return []

        headers = lines[0].split("\t")
        rows = []
        for line in lines[1:]:
            if not line.strip():
                continue
            values = line.split("\t")
            row_dict = {}
            for i, h in enumerate(headers):
                row_dict[h] = values[i] if i < len(values) else None
            rows.append(row_dict)
        return rows

    def execute(self, sql: str) -> bool:
        """Menjalankan pernyataan SQL (INSERT, UPDATE, DELETE)"""
        clean_sql = sql.replace('"', '\\"')
        cmd = f"mysql -u {PNET_DB_USER} -p{PNET_DB_PASS} {PNET_DB_NAME} -e \"{clean_sql}\""
        res = self.ssh.exec(cmd)
        return res["success"]

    def ensure_api_token(self, token: str = PNET_API_TOKEN, username: str = "admin") -> bool:
        """Memastikan token otentikasi API aktif di database sampai masa mendatang"""
        sql = f"UPDATE users SET cookie='{token}', session=2147483647 WHERE username='{username}';"
        return self.execute(sql)

    def get_users(self) -> list:
        """Mengambil semua pengguna PNETLab (Admin, Guru, Siswa)"""
        sql = "SELECT username, role, pod, offline, email FROM users ORDER BY role ASC, username ASC;"
        users = self.query(sql)
        role_map = {"0": "Admin", "1": "Guru", "2": "Siswa"}
        for u in users:
            u["role_name"] = role_map.get(str(u.get("role")), "Unknown")
        return users

    def get_students(self) -> list:
        """Mengambil daftar siswa saja (role 2)"""
        users = self.get_users()
        return [u for u in users if u.get("role") == "2"]

