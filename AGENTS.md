# 🤖 AGENTS.md - Panduan Teknis untuk Agen AI & Developer

> **Dokumen Panduan Arsitektur, Kredensial, Quirk Engine PNETLab, dan Runbook Troubleshooting.**  
> Dokumen ini dirancang khusus agar Agen AI (Antigravity, Cursor, Copilot, dsb.) dan Software Engineer dapat langsung memahami sistem, menavigasi kode, mengeksekusi operasi, serta mendiagnosis masalah tanpa *trial-and-error*.

---

## 1. Identitas Sistem & Target Environment

| Parameter | Detail | Catatan |
|---|---|---|
| **Sistem Operasi Host** | Ubuntu 18.04 LTS (Bionic Beaver) | Kernel Linux `4.15.x` x86_64 |
| **Aplikasi Utama** | PNETLab Community Edition (v5.3.11) | Berbasis UNetLab / EVE-NG Engine |
| **IP Target Server** | `192.168.8.115` | Terkoneksi via LAN / Virtual Bridge |
| **Port Web PNETLab** | `80` (HTTP) / `443` (HTTPS) | Apache2 & Laravel Store |
| **Port Controller Web** | `14725` (HTTP) | Service Standalone Flask (`pnet-controller`) |
| **Port SSH Remote** | `22` | Key-based authentication aktif (`ssh PNET`) |
| **Database Engine** | MySQL 5.7+ on `localhost:3306` | Database: `pnetlab_db` |
| **User Web Admin** | `admin` | Otomatis diverifikasi ke `pnetlab_db.users` (`role = 0`) |
| **User SSH Root** | `root` | Password: `root` |
| **User MySQL** | `pnetlab` | Password: `pnetlab` |

---

## 2. Peta Direktori & File Inti

### A. Repositori Lokal Pengembang (`c:\Aplikasi\PNETLab`)
```text
c:\Aplikasi\PNETLab\
├── server_app/
│   └── app.py              # Single-file Web Controller (Flask + DevOps UI)
├── bulk_users.py           # CLI Interaktif: Bulk User & Lab Permission
├── cli.py                  # CLI Master PNETLab Controller
├── config.py               # Konfigurasi terpusat (IP, Port, Kredensial, Path)
├── deploy_controller.py    # Script rsync/SFTP deploy aplikasi ke server
├── pnet_api.py             # Client REST API native PNETLab
├── pnet_controller.py      # Library controller gabungan tingkat tinggi
├── pnet_db.py              # Abstraksi query MySQL (SSH exec wrapper)
├── pnet_lab_parser.py      # Parser & manipulator XML topologi (.unl)
├── pnet_ssh.py             # Manager koneksi SSH & SFTP via Paramiko
├── pnet_user_manager.py    # Modul logika pembuatan akun, Pod, & penghapusan
├── AGENTS.md               # [File Ini] Panduan untuk Agen AI & Developer
├── FRAMEWORK.md            # Dokumentasi arsitektur sistem & REST API contracts
├── SKILLS.md               # Katalog kapabilitas & indeks kata kunci cepat
├── README.md               # Ringkasan overview aplikasi
└── requirements.txt        # Dependensi Python lokal (paramiko, requests, flask)
```

### B. Direktori di Server PNETLab (`root@192.168.8.115`)
```text
/opt/
├── pnet-controller/                    # Lokasi Aplikasi Controller Kita
│   ├── app.py                          # File python utama (Port 14725)
│   └── static/                         # Asset statis offline
│       ├── bootstrap.min.css
│       └── bootstrap.bundle.min.js
└── unetlab/
    ├── html/                           # Source code native PNETLab (PHP & Laravel)
    │   ├── api.php                     # Router REST API Slim Framework PNETLab
    │   ├── includes/
    │   │   ├── functions.php           # Logika workspace, role, & permissions
    │   │   ├── api_folders.php         # REST API folder explorer & labs listing
    │   │   └── __lab.php               # Class autentikasi (indentify) & enkripsi
    │   └── store/                      # Laravel 5 Admin Store PNETLab
    └── labs/                           # Direktori Repository File Lab (.unl)
        ├── Lab Guru/                   # Template Master Guru (contoh: Tester.unl)
        ├── Lab Siswa/
        │   └── 11 TKJ 2/               # Workspace Role 2 (File .unl siswa)
        └── Template/                   # Template bawaan sistem
```

### C. File Service Systemd
- File konfigurasi: `/etc/systemd/system/pnet-controller.service`
- Perintah kendali:
  ```bash
  systemctl start pnet-controller
  systemctl restart pnet-controller
  systemctl status pnet-controller
  journalctl -u pnet-controller -f
  ```

---

## 3. Skema Database PNETLab (`pnetlab_db`)

Database PNETLab menggunakan MySQL dengan tabel-tabel utama berikut:

### Tabel `users`
| Kolom | Tipe Data | Deskripsi & Nilai Standar |
|---|---|---|
| `pod` | `int(11)` | **Primary Key / Auto Increment**. Nomor Pod siswa (misal: 15, 16, 58). |
| `username` | `varchar(255)` | NISN Siswa (misal: `0103689055`). Unik. |
| `password` | `varchar(255)` | SHA-256 hash dari kata sandi teks polos. |
| `name` | `varchar(255)` | Nama lengkap siswa atau NISN jika nama belum ada. |
| `email` | `varchar(255)` | Email siswa (bisa `NULL`). |
| `role` | `int(11)` | ID Role: `0` (Admin), `1` (Guru/User biasa), `2` (Kelas misal `11 TKJ 2`). |
| `folder` | `varchar(255)` | Lokasi direktori lab saat login, contoh: `'/Lab Siswa/11 TKJ 2'`. |
| `user_workspace` | `varchar(255)` | **WAJIB NULL** untuk siswa normal! (Lihat Quirk #1). |
| `offline` | `int(11)` | `1` untuk akun mode offline sekolah. |
| `user_status` | `int(11)` | `1` = Aktif, `0` = Dinonaktifkan. |
| `expiration` | `int(11)` | `-1` = Tidak pernah kedaluwarsa. |
| `cookie` | `varchar(255)` | Token sesi aktif (GUID). Admin: `pnetlab_control_token_master`. |
| `session` | `int(11)` | Waktu Unix expiration sesi (misal: `2147483647`). |

### Tabel `user_roles`
| Kolom | Tipe Data | Deskripsi |
|---|---|---|
| `user_role_id` | `int(11)` | ID Role (misal: `1`, `2`). |
| `user_role_name` | `varchar(255)` | Nama Role (misal: `Siswa yang Mau`, `11 TKJ 2`). |
| `user_role_workspace` | `varchar(255)` | Root folder lab role tersebut (misal: `/Lab Siswa/11 TKJ 2`). |

### Tabel `lab_sessions`
| Kolom | Tipe Data | Deskripsi |
|---|---|---|
| `lab_session_pod` | `int(11)` | Pod ID yang sedang menjalankan lab. |
| `lab_session_path` | `varchar(255)` | Path file lab yang sedang dibuka. |

---

## 4. Analisis Quirk Kritis PNETLab (Crucial Quirks)

### ⚠️ Quirk #1: Konkatenasi Workspace Ganda (`user_workspace`)
- **Lokasi Kode**: `/opt/unetlab/html/includes/functions.php` baris 1905:
  ```php
  $workspace = $role['user_role_workspace']; // Misal: '/Lab Siswa/11 TKJ 2'
  if ($user[USER_WORKSPACE] != null && $user[USER_WORKSPACE] != '') {
      $workspace .= $user[USER_WORKSPACE];  // Menggabungkan string!
      $workspace = str_replace('//', '/', $workspace);
  }
  ```
- **Masalah Fatal**:
  Jika kolom `user_workspace` diisi string `/Lab Siswa/11 TKJ 2` atau `/Lab Siswa`, PNETLab akan menggabungkannya menjadi:
  `'/Lab Siswa/11 TKJ 2/Lab Siswa/11 TKJ 2'` atau `'/Lab Siswa/11 TKJ 2/Lab Siswa/'`.
  Akibatnya:
  1. PNETLab membuat subfolder duplikat otomatis di disk.
  2. Saat siswa login, browser melempar error: `"You do not have permission to access folder /Lab Siswa/11 TKJ 2/Lab Siswa/"`.
  3. Siswa terkurung dan tidak bisa membuka labnya.
- **Solusi Baku**:
  Untuk seluruh akun siswa, **`users.user_workspace` HARUS SELALU `NULL`**!
  Cukup isi `users.folder = '/Lab Siswa/11 TKJ 2'` dan `users.role = '2'`.

### ⚠️ Quirk #2: Siswa Dilarang Navigasi Naik/Mundur (Parent Folder Jail)
- **Lokasi Kode**: `/opt/unetlab/html/includes/functions.php` fungsi `checkWorkSpace($path)`:
  ```php
  $workspace = getWorkspace(); // '/Lab Siswa/11 TKJ 2/'
  if (strpos($path, $workspace) === 0) return true;
  throw new Exception('You do not have permission to access folder ' . $path);
  ```
- **Perilaku Desain**:
  Siswa dengan Role `11 TKJ 2` **sengaja dikurung** di `/Lab Siswa/11 TKJ 2`.
  Jika siswa mengklik tombol `..` (parent folder) atau breadcrumb `Lab Siswa` untuk naik ke level atas, sistem PNETLab sengaja menolak dengan pesan permission denied. Ini adalah proteksi resmi PNETLab agar siswa tidak bisa mengakses lab kelas lain atau lab guru.

### ⚠️ Quirk #3: Uninitialized String Offset -1 pada PHP 7+
- **Lokasi Kode**: `functions.php`:
  ```php
  if ($path[-1] != '/') $path .= '/';
  ```
- **Masalah**:
  Jika `$path` kosong `""`, PHP melempar `Uninitialized string offset: -1`.
- **Mitigasi**:
  Semua panggilan API `GET /api/folders` harus memastikan parameter query `?path=/Lab%20Siswa/...` tidak berupa string kosong.

### ⚠️ Quirk #4: Validasi Ketat Nama File Lab (`Cannot load lab, invalid filename (20001)`)
- **Lokasi Kode**: `/opt/unetlab/html/devices/functions.php` fungsi `checkLabFilename($s)` dan `checkLabName($s)`:
  ```php
  if (preg_match('/^[A-Za-z0-9_\s-]+\.unl$/', $s)) { return True; }
  ```
- **Masalah**:
  Regex bawaan PNETLab hanya mengizinkan huruf, angka, spasi, underscore (`_`), dan strip (`-`). Nama siswa yang mengandung **tanda titik (`.`)** seperti `MOCH. BAMBANG` / `M. Hamsin` atau **tanda petik (`'`)** seperti `M. Fa'is Rahman` akan memicu error `Cannot load lab, invalid filename (20001)`.
- **Solusi Baku**:
  1. Di Controller (`server_app/app.py`), seluruh proses kloning lab (`api_clone_lab_for_student` & `api_clone_batch_for_class`) wajib melewati fungsi `sanitize_lab_filename()` yang otomatis menghapus `.`, `'`, dan karakter non-alfanumerik (membutuhkan `import re` di bagian atas `app.py`).
  2. Sebagai proteksi lapis kedua di server ini, regex di `/opt/unetlab/html/devices/functions.php` juga telah diperluas.

### ⚠️ Quirk #5: Subnet `/32` saat Menggunakan Network `Management (Cloud0)`
- **Penyebab**:
  Bukan bug PNETLab, melainkan kebijakan DHCP Server pada modem/router sumber (`192.168.8.1`) yang mengaktifkan *Client/AP Isolation* (*point-to-point lease*), sehingga MikroTik RouterOS menerima IP `192.168.8.x/32` dengan gateway `onlink`.
- **Mitigasi**:
  Gunakan IP statik `/24` manual di MikroTik, nonaktifkan *AP/Client Isolation* di modem, atau gunakan tipe jaringan **`NAT`** bawaan PNETLab (`10.0.137.0/24`) jika hanya butuh akses internet.

---

## 5. Spesifikasi Format File XML Topologi (`.unl`)

File `.unl` di PNETLab sebenarnya adalah dokumen XML murni. Struktur elemen `<lab>` pada baris teratas menentukan kontrol hak akses:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<lab id="c93da4c2-9216-43bf-b586-b4feea7f516a" 
     name="0096264818" 
     version="1" 
     scripttimeout="300" 
     author="58" 
     openable="2" 
     openable_emails="58" 
     joinable="2" 
     joinable_emails="58" 
     editable="2" 
     editable_emails="58">
  <topology>
    <!-- Node routers, switches, networks -->
  </topology>
</lab>
```

### Arti Nilai Atribut Akses:
| Nilai Atribut | Label di UI PNETLab | Efek Perilaku |
|---|---|---|
| `0` | **Admin Only** | Hanya akun admin (`role = 0`) yang dapat mengakses. |
| `1` | **Everyone** | Seluruh pengguna yang login dapat mengakses. |
| `2` | **Admin and Special users** | Hanya admin dan nomor Pod yang terdaftar di atribut `*_emails` yang diizinkan! |

> **PENTING**:
> Atribut `*_emails` di PNETLab versi offline diisi dengan **Nomor Pod** siswa (contoh: `author="58"`, `openable_emails="58"`, `joinable_emails="58"`, `editable_emails="58"`).

---

## 6. Prosedur Operasional Cepat (Runbook Troubleshooting)

### Kasus 1: Siswa Mengalami "You do not have permission to access folder..."
1. Buka MySQL di server:
   ```bash
   mysql -u pnetlab -ppnetlab pnetlab_db -e "SELECT username, pod, role, folder, user_workspace FROM users WHERE username='<NISN>';"
   ```
2. Jika `user_workspace` tidak bernilai `NULL`, perbaiki seketika:
   ```bash
   mysql -u pnetlab -ppnetlab pnetlab_db -e "UPDATE users SET user_workspace = NULL, folder = '/Lab Siswa/11 TKJ 2' WHERE role='2';"
   ```
3. Bersihkan subfolder duplikat jika sempat dibuat oleh PNETLab:
   ```bash
   rm -rf "/opt/unetlab/labs/Lab Siswa/11 TKJ 2/Lab Siswa"
   ```

### Kasus 2: Controller Web Port 14725 Tidak Bisa Diakses
1. Cek status daemon:
   ```bash
   systemctl status pnet-controller
   ```
2. Jika mati, restart:
   ```bash
   systemctl restart pnet-controller
   ```
3. Cek log kesalahan runtime:
   ```bash
   journalctl -u pnet-controller -n 50 --no-pager
   ```

### Kasus 3: Memperbarui Kode & Deployment dari Windows ke Linux
Jalankan di PowerShell:
```powershell
python -c "from pnet_ssh import PnetSSH; s = PnetSSH(); s.upload_file('server_app/app.py', '/opt/pnet-controller/app.py'); s.exec('systemctl restart pnet-controller'); print('Updated!')"
```

### Kasus 4: Error `500 Internal Server Error` / `Unexpected token '<'` di Web Controller
Error `Unexpected token '<'` di browser berarti backend Flask mengembalikan halaman HTML error 500 alih-alih JSON.
1. Cek traceback Python langsung dari log systemd:
   ```bash
   journalctl -u pnet-controller -n 50 --no-pager
   ```
2. Pastikan tidak ada kesalahan sintaks atau modul yang lupa di-import (seperti `import re` untuk `sanitize_lab_filename`) dengan menjalankan:
   ```bash
   python3 -m py_compile /opt/pnet-controller/app.py
   ```
3. Restart service setelah perbaikan:
   ```bash
   systemctl restart pnet-controller
   ```

