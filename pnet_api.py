"""
PNETLab REST API Client
Menangani interaksi HTTP ke REST API PNETLab
"""
import requests
from typing import Dict, Any, Optional
from config import PNET_API_BASE, PNET_API_TOKEN

class PnetAPI:
    def __init__(self, base_url: str = PNET_API_BASE, token: str = PNET_API_TOKEN):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.session = requests.Session()
        self.session.cookies.set("token", self.token)

    def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        kwargs.setdefault("timeout", 10)
        try:
            resp = self.session.request(method, url, **kwargs)
            try:
                return resp.json()
            except Exception:
                return {
                    "code": resp.status_code,
                    "status": "raw",
                    "text": resp.text
                }
        except requests.RequestException as e:
            return {
                "code": 500,
                "status": "error",
                "message": str(e)
            }

    def get_auth_status(self) -> Dict[str, Any]:
        """Cek validitas login/token"""
        return self._request("GET", "/api/auth")

    def list_folders(self, path: str = "") -> Dict[str, Any]:
        """Melihat daftar folder dan file lab pada path tertentu"""
        endpoint = f"/api/folders{path}" if path else "/api/folders"
        return self._request("GET", endpoint)

    def get_lab_info(self, lab_path: str) -> Dict[str, Any]:
        """Mengambil data lab berdasarkan path lab"""
        clean_path = lab_path.strip("/")
        return self._request("GET", f"/api/labs/{clean_path}")

    def get_nodes(self) -> Dict[str, Any]:
        """Mengambil daftar node dalam lab sesi aktif"""
        return self._request("GET", "/api/labs/session/nodes")

    def start_all_nodes(self) -> Dict[str, Any]:
        """Menyalakan semua node dalam lab aktif"""
        return self._request("POST", "/api/labs/session/nodes/start")

    def stop_all_nodes(self) -> Dict[str, Any]:
        """Mematikan semua node dalam lab aktif"""
        return self._request("POST", "/api/labs/session/nodes/stop")

    def start_node(self, node_id: int) -> Dict[str, Any]:
        """Menyalakan node tertentu berdasarkan node_id"""
        return self._request("GET", f"/api/labs/session/nodes/{node_id}/start")

    def stop_node(self, node_id: int) -> Dict[str, Any]:
        """Mematikan node tertentu berdasarkan node_id"""
        return self._request("GET", f"/api/labs/session/nodes/{node_id}/stop")

    def wipe_node(self, node_id: int) -> Dict[str, Any]:
        """Wipe node tertentu (membersihkan startup config/nvram)"""
        return self._request("GET", f"/api/labs/session/nodes/{node_id}/wipe")

