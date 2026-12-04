"""
PNETLab User & Role Manager
Modul untuk mengelola pengguna (Admin, Guru, Siswa) dan pembuatan user secara massal (Bulk User Creation)
"""
import hashlib
from typing import List, Dict, Any, Optional
from pnet_ssh import PnetSSH
from pnet_db import PnetDB

class PnetUserManager:
    def __init__(self, ssh: Optional[PnetSSH] = None):
        self.ssh = ssh or PnetSSH()
        self.db = PnetDB(self.ssh)

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash password sesuai standar PNETLab (SHA256)"""
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    def get_roles(self) -> List[Dict[str, Any]]:
        """Mengambil semua role yang ada di tabel user_roles"""
        sql = "SELECT user_role_id, user_role_name, user_role_workspace, user_role_note FROM user_roles ORDER BY user_role_id ASC;"
        return self.db.query(sql)

    def get_role_by_id(self, role_id: int) -> Optional[Dict[str, Any]]:
        roles = self.get_roles()
        for r in roles:
            if str(r.get("user_role_id")) == str(role_id):
                return r
        return None

    def get_users_by_role(self, role_id: int) -> List[Dict[str, Any]]:
        """Mengambil semua pengguna berdasarkan role tertentu"""
        sql = f"SELECT pod, username, name, email, role, folder, offline, user_status FROM users WHERE role='{role_id}' ORDER BY pod ASC;"
        return self.db.query(sql)

    def is_username_exists(self, username: str) -> bool:
        """Cek apakah username sudah ada"""
        safe_user = username.replace("'", "''")
        sql = f"SELECT pod FROM users WHERE username='{safe_user}';"
        res = self.db.query(sql)
        return len(res) > 0

    def create_user(
        self,
        username: str,
        password: str,
        role_id: int,
        name: Optional[str] = None,
        email: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Membuat 1 akun offline baru di PNETLab
        """
        username = username.strip()
        if not username:
            return {"success": False, "message": "Username tidak boleh kosong"}

        if self.is_username_exists(username):
            return {"success": False, "message": f"Username '{username}' sudah terdaftar"}

        role_info = self.get_role_by_id(role_id)
        if not role_info:
            return {"success": False, "message": f"Role ID {role_id} tidak ditemukan"}

        workspace = role_info.get("user_role_workspace") or "/Lab Siswa"
        password_hash = self.hash_password(password)

        safe_user = username.replace("'", "''")
        safe_name = name.replace("'", "''") if name else safe_user
        if email:
            cleaned_email = email.replace("'", "''")
            safe_email = f"'{cleaned_email}'"
        else:
            safe_email = "NULL"
        safe_folder = workspace.replace("'", "''")

        sql = f"""
        INSERT INTO users (
            username, password, name, email, role, folder, user_workspace,
            offline, user_status, expiration
        ) VALUES (
            '{safe_user}', '{password_hash}', '{safe_name}', {safe_email}, '{role_id}', '{safe_folder}', NULL,
            1, 1, -1
        );
        """
        success = self.db.execute(sql)
        if not success:
            return {"success": False, "message": "Gagal menjalankan SQL INSERT"}

        # Ambil pod yang baru dibuat
        user_res = self.db.query(f"SELECT pod, username, role, folder FROM users WHERE username='{safe_user}';")
        pod = user_res[0].get("pod") if user_res else None

        return {
            "success": True,
            "username": username,
            "pod": pod,
            "role_id": role_id,
            "role_name": role_info.get("user_role_name"),
            "workspace": workspace
        }

    def bulk_create_users(
        self,
        user_list: List[Dict[str, str]],
        role_id: int,
        default_password: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Membuat banyak user sekaligus (Bulk Create)
        user_list: format [{'username': '0103689055', 'name': 'Dimas', 'password': '...'}, ...]
        """
        role_info = self.get_role_by_id(role_id)
        if not role_info:
            return {"success": False, "message": f"Role ID {role_id} tidak ditemukan"}

        results = {
            "role_id": role_id,
            "role_name": role_info.get("user_role_name"),
            "workspace": role_info.get("user_role_workspace"),
            "created": [],
            "skipped": [],
            "errors": []
        }

        for item in user_list:
            u_name = str(item.get("username", "")).strip()
            if not u_name:
                continue

            u_pass = item.get("password") or default_password or u_name
            full_name = item.get("name") or u_name
            u_email = item.get("email")

            if self.is_username_exists(u_name):
                results["skipped"].append({
                    "username": u_name,
                    "reason": "Sudah terdaftar"
                })
                continue

            res = self.create_user(
                username=u_name,
                password=u_pass,
                role_id=role_id,
                name=full_name,
                email=u_email
            )

            if res["success"]:
                results["created"].append({
                    "username": u_name,
                    "name": full_name,
                    "pod": res["pod"]
                })
            else:
                results["errors"].append({
                    "username": u_name,
                    "error": res["message"]
                })

        return results

    def delete_users_by_pods(self, pod_ids: List[int], delete_labs: bool = False) -> Dict[str, Any]:
        """
        Menghapus banyak user sekaligus berdasarkan daftar Pod ID
        (Admin dengan role 0 diproteksi agar tidak bisa terhapus)
        """
        if not pod_ids:
            return {"success": False, "message": "Daftar Pod ID kosong"}

        str_pods = [str(int(p)) for p in pod_ids if str(p).isdigit()]
        if not str_pods:
            return {"success": False, "message": "Tidak ada Pod ID valid"}

        pod_list_sql = ",".join(str_pods)

        # 1. Ambil info user yang akan dihapus (kecuali admin)
        sql_fetch = f"SELECT pod, username, name, role, folder FROM users WHERE pod IN ({pod_list_sql}) AND role != '0';"
        targets = self.db.query(sql_fetch)
        if not targets:
            return {"success": False, "message": "Tidak ada user siswa/guru yang ditemukan untuk dihapus"}

        target_pods = [t["pod"] for t in targets]
        target_pods_sql = ",".join(target_pods)

        # 2. Hapus sesi aktif di lab_sessions
        self.db.execute(f"DELETE FROM lab_sessions WHERE lab_session_pod IN ({target_pods_sql});")

        # 3. Hapus dari tabel users
        deleted_count = self.db.execute(f"DELETE FROM users WHERE pod IN ({target_pods_sql});")

        # 4. Hapus file lab jika diminta
        deleted_files = []
        if delete_labs:
            from config import LABS_DIR
            for t in targets:
                uname = t.get("username")
                name = t.get("name")
                folder = (t.get("folder") or "").strip("/")
                # Cek variasi nama file lab
                candidates = [f"{uname}.unl"]
                if name and name != "NULL":
                    candidates.append(f"{name}.unl")
                for c in candidates:
                    target_file = f"{LABS_DIR}/{folder}/{c}"
                    res = self.ssh.exec(f"rm -f '{target_file}'")
                    if res["success"]:
                        deleted_files.append(f"{folder}/{c}")

        return {
            "success": True,
            "deleted_count": len(targets),
            "users": targets,
            "deleted_files": deleted_files
        }

    def delete_users_by_usernames(self, usernames: List[str], delete_labs: bool = False) -> Dict[str, Any]:
        """Menghapus user berdasarkan daftar username / NISN"""
        if not usernames:
            return {"success": False, "message": "Daftar username kosong"}
        
        clean_unames = [f"'{u.strip()}'" for u in usernames if u.strip()]
        if not clean_unames:
            return {"success": False, "message": "Tidak ada username valid"}

        sql = f"SELECT pod FROM users WHERE username IN ({','.join(clean_unames)}) AND role != '0';"
        rows = self.db.query(sql)
        pods = [int(r["pod"]) for r in rows if r.get("pod")]
        return self.delete_users_by_pods(pods, delete_labs=delete_labs)

    def delete_users_by_role(self, role_id: int, delete_labs: bool = False) -> Dict[str, Any]:
        """Menghapus SEMUA user dalam role tertentu (kecuali admin)"""
        sql = f"SELECT pod FROM users WHERE role='{role_id}' AND role != '0';"
        rows = self.db.query(sql)
        pods = [int(r["pod"]) for r in rows if r.get("pod")]
        return self.delete_users_by_pods(pods, delete_labs=delete_labs)
