"""
PNETLab SSH & SFTP Manager
Menangani eksekusi perintah remote dan transfer file via SSH/SFTP
"""
import os
import paramiko
from config import PNET_HOST, PNET_SSH_PORT, PNET_SSH_USER, PNET_SSH_PASS

class PnetSSH:
    def __init__(self, host=PNET_HOST, port=PNET_SSH_PORT, user=PNET_SSH_USER, password=PNET_SSH_PASS):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self._client = None
        self._sftp = None

    def get_client(self) -> paramiko.SSHClient:
        if self._client is None or not self._client.get_transport() or not self._client.get_transport().is_active():
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            # Coba key-based dulu (id_ed25519/id_rsa), fallback ke password
            try:
                client.connect(self.host, port=self.port, username=self.user, timeout=10)
            except Exception:
                client.connect(self.host, port=self.port, username=self.user, password=self.password, timeout=10)
            self._client = client
        return self._client

    def exec(self, command: str, timeout: int = 30) -> dict:
        """Menjalankan perintah Linux di server PNETLab"""
        client = self.get_client()
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        exit_code = stdout.channel.recv_exit_status()
        out = stdout.read().decode('utf-8', errors='replace').strip()
        err = stderr.read().decode('utf-8', errors='replace').strip()
        return {
            "success": exit_code == 0,
            "exit_code": exit_code,
            "stdout": out,
            "stderr": err
        }

    def get_sftp(self) -> paramiko.SFTPClient:
        if self._sftp is None:
            client = self.get_client()
            self._sftp = client.open_sftp()
        return self._sftp

    def upload_file(self, local_path: str, remote_path: str):
        """Upload file ke server PNETLab"""
        sftp = self.get_sftp()
        sftp.put(local_path, remote_path)

    def download_file(self, remote_path: str, local_path: str):
        """Download file dari server PNETLab"""
        sftp = self.get_sftp()
        sftp.get(remote_path, local_path)

    def get_system_metrics(self) -> dict:
        """Mengambil metrik sistem server PNETLab (CPU, RAM, Disk, Uptime)"""
        res_mem = self.exec("free -b | grep Mem:")
        res_disk = self.exec("df -B1 / | tail -n 1")
        res_uptime = self.exec("uptime -p")
        res_load = self.exec("cat /proc/loadavg")
        res_version = self.exec("cat /opt/unetlab/version 2>/dev/null || echo 'Unknown'")

        mem_info = {}
        if res_mem["success"]:
            parts = res_mem["stdout"].split()
            if len(parts) >= 7:
                total = int(parts[1])
                used = int(parts[2])
                available = int(parts[6])
                mem_info = {
                    "total_gb": round(total / (1024**3), 2),
                    "used_gb": round(used / (1024**3), 2),
                    "available_gb": round(available / (1024**3), 2),
                    "used_percent": round((used / total) * 100, 1)
                }

        disk_info = {}
        if res_disk["success"]:
            parts = res_disk["stdout"].split()
            if len(parts) >= 6:
                total = int(parts[1])
                used = int(parts[2])
                avail = int(parts[3])
                disk_info = {
                    "total_gb": round(total / (1024**3), 2),
                    "used_gb": round(used / (1024**3), 2),
                    "free_gb": round(avail / (1024**3), 2),
                    "used_percent": parts[4]
                }

        return {
            "uptime": res_uptime["stdout"],
            "load_average": res_load["stdout"],
            "version": res_version["stdout"],
            "memory": mem_info,
            "disk": disk_info
        }

    def close(self):
        if self._sftp:
            try:
                self._sftp.close()
            except Exception:
                pass
            self._sftp = None
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

