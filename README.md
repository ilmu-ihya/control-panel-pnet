# 🚀 PNETLab Control Panel & Orchestrator

[![Python Version](https://img.shields.io/badge/python-3.6+-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/framework-Flask-green.svg)](https://flask.palletsprojects.com/)
[![Target](https://img.shields.io/badge/target-PNETLab%205.x%20%2F%20EVE--NG-orange.svg)](https://pnetlab.com/)
[![UI Style](https://img.shields.io/badge/ui-DevOps%20Dark%20Console-cyan.svg)](#)

Aplikasi Orchestrator & Web Control Panel modern berbasis **Flask + DevOps Terminal Interface** (Port `14725`) yang dirancang khusus untuk mempermudah administrator lab jaringan, guru SMK/Dosen, dan instruktur dalam mengelola server **PNETLab Community Edition (v5.x)** maupun **UNetLab / EVE-NG Engine**.

---

## 📋 Prasyarat Aplikasi & Kebutuhan Sistem (Requirements)

Sebelum memasang aplikasi ini, pastikan sistem Anda memenuhi prasyarat berikut:

### 1. Di Sisi Server Host (PNETLab VM / Baremetal)
* **Sistem Operasi**: Ubuntu 18.04 LTS (Bionic), Ubuntu 20.04 LTS (Focal), atau Debian x86_64.
* **Engine Lab**: PNETLab Community Edition (v5.3.x ke atas) atau UNetLab / EVE-NG.
* **Python Runtime**: Python 3.6 ke atas (bawaan Ubuntu 18.04/20.04).
* **Dependensi Python Server**:
  ```bash
  apt-get update
  apt-get install -y python3 python3-pip
  pip3 install flask
  ```
* **Database**: MySQL 5.7+ / MariaDB aktif pada `localhost:3306` (database `pnetlab_db`).
* **Jaringan / Port**:
  * Port `14725` (HTTP) terbuka untuk Controller Web Panel.
  * Port `22` (SSH) aktif untuk remote maintenance.
  * Port `80` / `443` untuk Web GUI native PNETLab.

### 2. Di Sisi Client / Komputer Pengembang (Opsional untuk Remote Admin)
* **OS**: Windows 10/11, Linux, atau macOS.
* **Python Runtime**: Python 3.8 ke atas.
* **Dependensi Library Client**:
  ```bash
  pip install -r requirements.txt
  ```
  *(Berisi: `Flask`, `paramiko`, `requests`)*.
* **Koneksi Jaringan**: Terhubung satu segmen LAN / Bridge / VPN dengan IP host PNETLab.

---

## ✨ Fitur-Fitur Utama

### 1. 📊 Telemetri Sistem & Hypervisor Monitor (Tab 01)
* Pemantauan penggunaan CPU, RAM fisik, dan virtual memory secara real-time.
* Pemantauan proses hypervisor yang sedang berjalan (QEMU, IOL, Dynamips).
* Informasi uptime sistem, load average, dan ringkasan total pengguna, siswa, serta file lab.

### 2. ⚡ Engine Pembuatan Akun Siswa Massal (Tab 02)
* Pembuatan puluhan akun siswa dalam hitungan detik hanya dengan menempelkan daftar NISN / Username.
* **Auto-Increment Pod ID**: Mengalokasikan nomor Pod berikutnya secara urut tanpa tumpang tindih.
* **Fleksibilitas Kata Sandi**:
  * Opsi 1: Kata sandi otomatis sama dengan nomor NISN (rekomendasi sekolah).
  * Opsi 2: Kata sandi seragam satu kelas (misal: `Smk@2026`).
  * Disimpan menggunakan enkripsi hash **SHA-256** standar PNETLab.
* **🛡️ Solusi Anti-Jail Workspace**: Mencegah bug native PNETLab (`user_workspace = NULL`), sehingga siswa bebas dari error *"You do not have permission to access folder..."*.

### 3. 🛠️ Orchestrator & Batch Duplikasi Lab (.unl) Satu Kelas (Tab 03)
* Menduplikasi template master lab guru (contoh: `Lab Guru/MikroTik_Dasar.unl`) menjadi lab individual untuk seluruh siswa di kelas target dengan satu klik.
* **Automated XML Permissions Locking**:
  * `Who can Open?` $\rightarrow$ Khusus Admin dan Pod siswa terkait.
  * `Who can Join?` $\rightarrow$ Khusus Admin dan Pod siswa terkait.
  * `Who can Edit?` $\rightarrow$ Khusus Admin dan Pod siswa terkait.
* **Sanitasi Karakter Nama File**: Otomatis membersihkan tanda baca seperti titik (`.`) atau petik (`'`) pada nama siswa, mencegah error native PNETLab: `Cannot load lab, invalid filename (20001)`.
* Penetapan izin kepemilikan file web server (`chown www-data:www-data`) secara otomatis.

### 4. 👥 Manajemen Pengguna & Penghapusan Massal (Tab 04)
* Filter roster siswa berdasarkan kelas/role.
* Pencarian cepat berdasarkan NISN atau Nama Siswa.
* **Hapus Massal Selektif**: Hapus siswa dengan mencentang tabel atau menempelkan daftar NISN.
* **Opsi Purge File Lab Terkait**: Sakelar opsional untuk sekaligus membersihkan file `.unl` milik siswa dari storage server.
* **Proteksi Admin**: Akun admin (`role = 0`) otomatis terlindungi dari penghapusan tidak disengaja.

### 5. 🛑 Monitoring Sesi Lab Aktif & Kontrol Selektif (Tab 05)
* Menampilkan daftar sesi lab yang sedang berjalan, nomor Pod, nama siswa, file lab, status node, dan indikator `MENYALA` / `IDLE`.
* **Aman untuk Siswa Presentasi**:
  * **Tombol `🛑 Stop`**: Mematikan node router/switch siswa tertentu tanpa menutup labnya.
  * **Tombol `⚡ Destroy`**: Menutup sesi, mematikan node, membersihkan Linux network bridge (`brctl delbr`), dan merapikan folder temporary `/opt/unetlab/tmp/<session_id>`. File master `.unl` siswa tetap aman utuh.
  * Anda dapat memilih sesi mana saja yang ingin dihentikan/ditutup, sehingga **siswa yang sedang presentasi atau ujian tetap menyala normal**.

---

## 📂 Struktur Direktori Proyek

```text
├── server_app/                         # Aplikasi Standalone Web Controller
│   ├── app.py                          # File python utama (Flask service Port 14725)
│   ├── session_manager.php             # Script backend helper kendali sesi lab PNETLab
│   ├── pnet-controller.service         # File unit Linux Systemd
│   └── static/                         # Asset CSS & JS offline (tanpa butuh CDN internet)
│       ├── bootstrap.min.css
│       └── bootstrap.bundle.min.js
├── bulk_users.py                       # CLI Interaktif: Bulk User & Lab Permission
├── cli.py                              # Master CLI PNETLab Controller
├── config.py                           # Konfigurasi terpusat (IP, Port, Kredensial, Path)
├── deploy_controller.py                # Script otomatis upload & deploy ke server via SSH/SFTP
├── pnet_api.py                         # Client REST API native PNETLab (Slim API)
├── pnet_controller.py                  # Library controller gabungan tingkat tinggi
├── pnet_db.py                          # Abstraksi query MySQL (SSH exec wrapper)
├── pnet_lab_parser.py                  # Parser & manipulator XML topologi (.unl)
├── pnet_ssh.py                         # Manager koneksi SSH & SFTP via Paramiko
├── pnet_user_manager.py                # Modul logika pembuatan akun, Pod, & penghapusan
├── AGENTS.md                           # Panduan arsitektur & dokumentasi internal
├── FRAMEWORK.md                        # Dokumentasi arsitektur sistem & REST API contracts
├── SKILLS.md                           # Katalog kapabilitas & buku panduan operasional
├── install.sh                          # Script instalasi otomatis satu perintah di server PNETLab
└── requirements.txt                    # Dependensi Python lokal
```

---

## 🚀 Panduan Instalasi & Menjalankan

### Cara 1: Instalasi Langsung di Server PNETLab (Paling Mudah & Direkomendasikan)

Cukup masuk ke terminal/SSH server PNETLab Anda sebagai `root`, lalu jalankan 3 perintah berikut:

```bash
git clone https://github.com/ilmu-ihya/control-panel-pnet.git
cd control-panel-pnet
sudo bash install.sh
```

Script `install.sh` otomatis melakukan semua langkah ini:
1. Memastikan `python3` dan `Flask` terpasang.
2. Menyalin aplikasi ke `/opt/pnet-controller/` beserta asset statis offline.
3. Memasang & mengaktifkan layanan systemd `pnet-controller` (port `14725`).
4. Membuka port `14725` di firewall (`ufw`, jika aktif) dan menampilkan URL akses server Anda.

> **Login Otomatis**: Anda tidak perlu mengatur password baru! Panel ini **otomatis membaca & memverifikasi password Admin Web PNETLab Anda** langsung dari database `pnetlab_db` (`role = 0`).

---

### Cara 2: Deploy Remote dari Komputer Pengembang (Windows/Linux)

1. Clone repositori ini di komputer Anda:
   ```bash
   git clone https://github.com/ilmu-ihya/control-panel-pnet.git
   cd control-panel-pnet
   ```
2. Pasang dependensi lokal:
   ```bash
   pip install -r requirements.txt
   ```
3. Sesuaikan IP server dan kredensial SSH pada file `config.py` (atau atur via environment variable `PNET_HOST`, `PNET_SSH_PASS`).
4. Jalankan script deploy:
   ```bash
   python deploy_controller.py
   ```
   *Script akan otomatis mengunggah file ke `/opt/pnet-controller/`, memasang systemd service, dan menjalankannya.*

---

### 🔄 Cara Update dari GitHub di Server / PC Lain

Jika sudah pernah melakukan `git clone` sebelumnya dan ingin mengambil pembaruan terbaru:

1. **Tarik update terbaru dari GitHub**:
   ```bash
   cd control-panel-pnet
   git pull origin main
   ```
   *(Jika terjadi konflik akibat perubahan lokal dan ingin menyamakan 100% dengan versi GitHub, jalankan: `git fetch origin && git reset --hard origin/main`)*

2. **Terapkan update ke server PNETLab**:
   - **Jika langsung di server PNETLab (Ubuntu/Debian)**:
     ```bash
     sudo bash install.sh
     ```
   - **Jika dari PC/laptop Windows atau Linux lain (remote)**:
     ```bash
     python deploy_controller.py
     ```

---

## 🌐 Mengakses Antarmuka Web

Buka browser dan arahkan ke alamat server PNETLab Anda:
```text
http://<IP_SERVER_PNETLAB>:14725
Contoh: http://192.168.8.115:14725
```
* **Kata Sandi Login**: Masukkan **kata sandi Admin Web PNETLab** Anda seperti biasa (otomatis terbaca dari database `pnetlab_db`).

---

## 📡 Katalog Endpoint REST API

Web Controller ini menyediakan antarmuka REST API internal yang lengkap:

| Metode | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/api/overview` | Telemetri CPU, RAM, jumlah pengguna, dan lab aktif |
| `GET` | `/api/roles` | Daftar seluruh kelas / role lab |
| `GET` | `/api/role-summary?role_id=2` | Rincian workspace kelas dan daftar lab yang sudah ada |
| `GET` | `/api/templates` | Daftar seluruh template master lab yang tersedia |
| `GET` | `/api/users?role_id=2` | Daftar siswa yang terdaftar pada role tertentu |
| `POST` | `/api/users/bulk` | Pembuatan akun siswa massal |
| `POST` | `/api/users/delete-bulk` | Penghapusan akun siswa massal (+ opsi purge lab) |
| `GET` | `/api/labs/by-role?role_id=2` | Daftar file `.unl` pada workspace kelas |
| `POST` | `/api/labs/clone-batch-for-class` | Duplikasi template lab master untuk seluruh kelas |
| `GET` | `/api/lab-sessions` | Monitoring sesi lab aktif & node running |
| `POST` | `/api/lab-sessions/stop` | Hentikan node pada sesi tertentu secara selektif |
| `POST` | `/api/lab-sessions/destroy` | Tutup sesi dan bersihkan bridge sementara |

---

## 🛠️ Quirk PNETLab yang Telah Diatasi

1. **Quirk Double Workspace (`user_workspace`)**:
   PNETLab memiliki bug penggabungan string ganda jika kolom `users.user_workspace` diisi. Controller ini secara baku mengatur `user_workspace = NULL`, sehingga siswa tidak pernah terkurung di subfolder duplikat.
2. **Quirk Regex Nama File Lab (Error 20001)**:
   PNETLab menolak karakter titik (`.`) atau petik (`'`) pada nama file `.unl`. Controller ini otomatis membersihkan nama file saat kloning dilakukan sehingga lab selalu berhasil dibuka.
3. **Quirk Pembersihan Sesi Temporary**:
   Ketika lab siswa macet, menghapus sesi via PHP engine (`session_manager.php`) memastikan interface bridge Linux (`brctl delbr`) dan direktori `/opt/unetlab/tmp/<session>` terhapus bersih tanpa meninggalkan sisa memori.

---

## 📄 Lisensi & Kontribusi

Proyek ini dirilis secara terbuka di bawah lisensi [MIT License](LICENSE).  
Kontribusi, perbaikan bug, dan penambahan fitur sangat dipersilakan melalui *Pull Request* atau *Issue* di GitHub.
