# 🏗️ FRAMEWORK.md - Arsitektur Kerangka Kerja & Spesifikasi API

> **Dokumen Spesifikasi Arsitektur Sistem, Komponen Backend, Diagram Alur Data, dan Kontrak REST API Controller Port 14725.**

---

## 1. Diagram Arsitektur Sistem

Ekosistem controller dibangun dengan arsitektur *sidecar lightweight control plane* yang berjalan berdampingan langsung dengan engine native PNETLab:

```mermaid
graph TD
    User["Client Browser / DevOps Admin<br/>(http://192.168.8.115:14725)"]

    subgraph PNETLab_Server["Host Server PNETLab (192.168.8.115)"]
        subgraph Sidecar_Controller["Standalone Controller Service (Port 14725)"]
            Flask["Flask Web App<br/>(/opt/pnet-controller/app.py)"]
            Static["Offline Static Assets<br/>(/opt/pnet-controller/static)"]
        end

        subgraph Native_PNETLab["Native PNETLab Engine (Port 80/443)"]
            Apache["Apache2 Web Server"]
            SlimAPI["PHP Slim REST API<br/>(/api/*)"]
            LaravelStore["Laravel 5 Admin Store<br/>(/store/public/*)"]
        end

        subgraph Storage_and_DB["Data & State Persistence"]
            MySQL[("MySQL Database<br/>pnetlab_db<br/>(users, user_roles)")]
            LabFiles[("Lab Repository<br/>/opt/unetlab/labs/<br/>(*.unl XML)")]
            LinuxProc[("Linux Kernel Telemetry<br/>/proc/meminfo, ps, stat")]
        end
    end

    User -->|HTTP Requests| Flask
    Flask -->|Direct Process Query| LinuxProc
    Flask -->|Direct SQL Exec| MySQL
    Flask -->|XML ElementTree RW| LabFiles
    Apache --> SlimAPI
    SlimAPI --> MySQL
    SlimAPI --> LabFiles
```

---

## 2. Dekomposisi Komponen & Modul Kode

### 1. `config.py` (Konfigurasi Global)
Penyimpan parameter terpusat untuk komunikasi remote dari workstation ke server PNETLab:
- `PNET_HOST = "192.168.8.115"`
- `PNET_SSH_PORT = 22`
- `PNET_SSH_USER = "root"`
- `PNET_SSH_PASS = "root"`
- `PNET_WEB_ADMIN = "admin"`
- `PNET_WEB_PASS = "<PASSWORD_ADMIN_PNETLAB>"` (atau `os.getenv("PNET_WEB_PASS")`)
- `PNET_DB_USER = "pnetlab"` / `PNET_DB_PASS = "pnetlab"` / `PNET_DB_NAME = "pnetlab_db"`

### 2. `pnet_ssh.py` (Remote Execution & SFTP)
Menyediakan layer abstraksi koneksi remote menggunakan library `paramiko`:
- **`exec(command, timeout=30)`**: Menjalankan perintah bash Linux pada server remote dan menangkap `stdout`, `stderr`, dan `exit_code`.
- **`upload_file(local_path, remote_path)`**: Transfer file via SFTP pipeline.
- **`download_file(remote_path, local_path)`**: Mengunduh file dari server.

### 3. `pnet_db.py` (MySQL Database Wrapper)
Menjalankan perintah SQL pada database `pnetlab_db` secara efisien melalui tunnel SSH:
- **`query(sql)`**: Menjalankan `SELECT` dan mengembalikan output ter-parse dalam bentuk `List[Dict[str, Any]]`.
- **`execute(sql)`**: Menjalankan perintah `INSERT`, `UPDATE`, atau `DELETE`.
- **`ensure_api_token(token, username)`**: Mengaktifkan cookie token API di tabel `users`.

### 4. `pnet_lab_parser.py` (XML ElementTree Engine)
Menangani manipulasi dokumen XML topologi lab (`*.unl`):
- **`parse_lab(filepath)`**: Membaca atribut root `<lab>`: ID, Author, Openable, Joinable, Editable.
- **`set_permissions(filepath, author_pod, open_mode, join_mode, edit_mode)`**: Memperbarui hak akses topologi lab untuk nomor Pod tertentu.
- **`clone_lab(source_path, dest_path, new_name, author_pod)`**: Membuat salinan baru dari template master dengan UUID baru dan hak akses terkunci ke Pod siswa.

### 5. `pnet_user_manager.py` (User & Pod Lifecycle Management)
Logika tingkat tinggi pembuatan dan penghapusan akun siswa:
- **`bulk_create_users(users_data, role_id, pwd_mode, default_pwd)`**: Membuat puluhan/ratusan akun siswa dalam 1 batch, mengalokasikan nomor Pod berikutnya secara urut, dan mengisi `user_workspace = NULL`.
- **`delete_users(pod_ids, usernames, delete_labs)`**: Menghapus akun siswa sekaligus menghapus file `.unl` miliknya dari filesystem (akun admin dilindungi secara ketat).

### 6. `server_app/app.py` (Full-Stack Standalone Controller)
Aplikasi web Flask self-contained yang berjalan langsung di server Linux pada port `14725`:
- Dilengkapi template HTML/CSS/JS modern bergaya DevOps.
- Endpoint REST API lengkap untuk dashboard overview, alokasi pod, duplikasi topologi, dan penghapusan akun.

---

## 3. Diagram Alur Kerja (Core Workflows)

### A. Alur Kerja Pembuatan Akun Massal (Bulk User Provisioning)
```mermaid
sequenceDiagram
    autonumber
    actor Admin as Admin Web (Port 14725)
    participant Ctrl as Controller (Flask)
    participant DB as MySQL (pnetlab_db)
    participant FS as Linux Filesystem

    Admin->>Ctrl: POST /api/users/bulk (Role ID, NISN List, Pwd Mode)
    Ctrl->>DB: Query user_roles WHERE user_role_id = role_id
    DB-->>Ctrl: Ambil user_role_workspace (misal /Lab Siswa/11 TKJ 2)
    loop Setiap NISN Siswa
        Ctrl->>DB: Cek keberadaan username (SELECT pod WHERE username = nisn)
        alt Username Sudah Ada
            Ctrl-->>Ctrl: Lewati (Skip duplicate)
        else Username Belum Ada
            Ctrl-->>Ctrl: Hash password = SHA256(nisn atau passphrase)
            Ctrl->>DB: INSERT INTO users (username, password, role, folder, user_workspace=NULL)
            DB-->>Ctrl: Alokasikan POD auto_increment
        end
    end
    Ctrl->>FS: Pastikan direktori workspace ada (mkdir -p)
    Ctrl-->>Admin: Kembalikan JSON (created_count, daftar pod & password)
```

### B. Alur Kerja Duplikasi Topologi Satu Kelas (Class-wide Lab Orchestration)
```mermaid
sequenceDiagram
    autonumber
    actor Admin as Admin Web
    participant Ctrl as Controller
    participant DB as MySQL
    participant FS as Lab Filesystem (/opt/unetlab/labs)

    Admin->>Ctrl: POST /api/labs/clone-batch-for-class (Role ID, Template Path)
    Ctrl->>DB: Ambil seluruh siswa dengan role tersebut (SELECT pod, username, name)
    DB-->>Ctrl: Daftar siswa (Pod 15, Pod 16, Pod 58, ...)
    Ctrl->>FS: Baca XML Template Master (Lab Guru/Tester.unl)
    loop Setiap Siswa di Kelas
        Ctrl-->>Ctrl: Cek apakah <NISN>.unl sudah ada di direktori kelas
        alt File Belum Ada
            Ctrl-->>Ctrl: Generate new UUIDv4
            Ctrl-->>Ctrl: Set author=pod, openable=2, emails=pod
            Ctrl->>FS: Tulis file /Lab Siswa/11 TKJ 2/<NISN>.unl
            Ctrl->>FS: Set permission (chmod 644, chown www-data:www-data)
        end
    end
    Ctrl-->>Admin: Kembalikan ringkasan (created_count, skipped_count)
```

---

## 4. Kontrak Spesifikasi REST API Controller (Port 14725)

Seluruh endpoint API mengembalikan respons format JSON:

### 1. `GET /api/overview`
Mengambil ringkasan metrik kesehatan sistem, kapasitas memori/disk, daftar role, dan proses yang berjalan.
- **Response Contoh (200 OK):**
  ```json
  {
    "success": true,
    "stats": {
      "version": "5.3.11",
      "uptime": "2 days, 14:20",
      "memory": {"total_gb": 15.6, "used_gb": 4.2, "available_gb": 11.4},
      "disk": {"total_gb": 100.2, "used_gb": 32.1, "free_gb": 68.1, "percent": "32%"},
      "running_nodes": [],
      "running_count": 0
    },
    "counts": {
      "total_users": 32,
      "students": 29,
      "teachers": 0,
      "admins": 3,
      "total_labs": 33
    },
    "roles": [
      {"user_role_id": 1, "user_role_name": "Siswa yang Mau", "user_role_workspace": "/Lab Siswa"},
      {"user_role_id": 2, "user_role_name": "11 TKJ 2", "user_role_workspace": "/Lab Siswa/11 TKJ 2"}
    ]
  }
  ```

### 2. `GET /api/roles`
Mengambil seluruh daftar role yang ada di database.

### 3. `GET /api/role-summary?role_id=2`
Mengambil detail workspace, total siswa, dan daftar file `.unl` yang ada di dalam folder workspace role tersebut.

### 4. `GET /api/templates`
Mencari seluruh file master `.unl` di `/opt/unetlab/labs/Lab Guru/` dan `/opt/unetlab/labs/` yang dapat digunakan sebagai template topologi.

### 5. `GET /api/users?role_id=2`
Mengambil daftar siswa berdasarkan filter role ID (atau seluruh user jika parameter diabaikan).

### 6. `POST /api/users/bulk`
Membuat banyak akun siswa sekaligus.
- **Request Body:**
  ```json
  {
    "role_id": "2",
    "password_mode": "nisn",
    "default_password": "",
    "users": ["0103689055", "0105099562", "0098513659"]
  }
  ```
- **Response Contoh (200 OK):**
  ```json
  {
    "success": true,
    "created_count": 3,
    "skipped_count": 0,
    "created": [
      {"username": "0103689055", "name": "0103689055", "pod": 66, "password": "0103689055"}
    ],
    "skipped": []
  }
  ```

### 7. `POST /api/users/delete-bulk`
Menghapus banyak siswa berdasarkan nomor Pod atau NISN, dengan opsi pembersihan file `.unl`.
- **Request Body:**
  ```json
  {
    "pod_ids": [66, 67],
    "usernames": [],
    "delete_labs": true
  }
  ```

### 8. `GET /api/labs/by-role?role_id=2`
Mengambil seluruh lab yang ada di folder kelas tersebut beserta status hak akses XML (`openable`, `joinable`, `editable`, `author`).

### 9. `POST /api/labs/set-permission`
Memperbarui hak akses file `.unl` tertentu ke nomor Pod siswa.
- **Request Body:**
  ```json
  {
    "relative_path": "Lab Siswa/11 TKJ 2/0096264818.unl",
    "pod_id": "58",
    "open_mode": "2",
    "join_mode": "2",
    "edit_mode": "2"
  }
  ```

### 10. `POST /api/labs/clone-batch-for-class`
Menduplikasi template master untuk seluruh siswa di kelas target. Nama file `.unl` dan atribut `<lab name="...">` otomatis disanitasi melalui `sanitize_lab_filename()` (menghapus titik `.`, petik `'`, dan karakter ilegal) untuk mencegah error native PNETLab `20001 (invalid filename)`.
- **Request Body:**
  ```json
  {
    "role_id": "2",
    "template_path": "Lab Guru/Tester.unl"
  }
  ```

> **Catatan Route Utilitas**: Tersedia juga `GET /favicon.ico` yang mengembalikan HTTP `204 No Content` agar konsol browser tetap bersih tanpa warning 404.

### 11. `GET /api/lab-sessions`
Mengambil daftar seluruh sesi lab yang sedang aktif di PNETLab (monitoring real-time node running & session status).
- **Query Parameter:** `?role_id=2` (opsional, memfilter berdasarkan role/kelas).
- **Response Contoh:**
  ```json
  {
    "success": true,
    "sessions": [
      {
        "lab_session_id": "31",
        "lab_session_pod": "70",
        "username": "0105449725",
        "student_name": "0105449725",
        "user_role_name": "11 TKJ 2",
        "lab_session_path": "/Lab Siswa/11 TKJ 2/0105449725.unl",
        "filename": "0105449725.unl",
        "running_nodes": "2",
        "total_nodes": "2",
        "is_running": true,
        "status_label": "MENYALA"
      }
    ]
  }
  ```

### 12. `POST /api/lab-sessions/stop`
Menghentikan (*stop*) node pada sesi lab yang dipilih secara selektif tanpa menghancurkan (*destroy*) struktur sesi. Sesi siswa yang tidak dipilih tetap berjalan normal.
- **Request Body:**
  ```json
  {
    "session_ids": ["31", "30"]
  }
  ```

### 13. `POST /api/lab-sessions/destroy`
Menutup sesi lab (*destroy*), menghentikan node, membersihkan network bridge (`brctl delbr`), dan menghapus direktori temporary `/opt/unetlab/tmp/<session_id>`. File lab asli siswa (`.unl`) tetap aman tersimpan.
- **Request Body:**
  ```json
  {
    "session_ids": ["31"]
  }
  ```



