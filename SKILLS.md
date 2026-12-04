# ⚡ SKILLS.md - Katalog Kapabilitas & Indeks Kata Kunci Cepat

> **Buku Petunjuk Operasional & Indeks Kata Kunci untuk Troubleshooting Cepat dan Pencarian Fungsi Aplikasi.**

---

## 1. Indeks Pencarian Cepat Kata Kunci (Keyword Quick Reference)

Gunakan tabel ini untuk mencari solusi atau letak fungsi berdasarkan kata kunci kendala yang dihadapi:

| Kata Kunci / Kendala | Lokasi File / Modul | Fungsi / Handler Utama | Solusi / Perintah Cepat |
|---|---|---|---|
| **Bulk User / Buat Akun Massal** | `server_app/app.py`<br/>`pnet_user_manager.py`<br/>`bulk_users.py` | `api_users_bulk()`<br/>`bulk_create_users()` | Buka Web Port `14725` Tab `[02 // PEMBUATAN AKUN MASSAL]` atau jalankan `python bulk_users.py`. |
| **Permission Denied / Akses Ditolak di Folder** | `/opt/unetlab/html/includes/functions.php`<br/>MySQL: `pnetlab_db.users` | `checkWorkSpace()`<br/>`getWorkspace()` | Pastikan `users.user_workspace` bernilai **`NULL`**! Siswa dikurung di workspacenya, tidak boleh naik ke parent folder. |
| **Folder Dobel / Mengganda (`.../Lab Siswa/11 TKJ 2/Lab Siswa`)** | MySQL: `pnetlab_db.users`<br/>`server_app/app.py` | `user_workspace = NULL` | Jalankan: `UPDATE users SET user_workspace = NULL WHERE role = '2';` lalu hapus folder duplikat di disk. |
| **Who Can Open / Who Can Join / Who Can Edit** | `pnet_lab_parser.py`<br/>`server_app/app.py` | `set_lab_permissions()`<br/>`parse_lab_permissions()` | Atur atribut XML `.unl`: `openable="2"`, `openable_emails="<PodID>"`, `joinable="2"`, `editable="2"`. |
| **Buat Lab Otomatis Satu Kelas (Batch Clone)** | `server_app/app.py`<br/>`pnet_lab_parser.py` | `api_clone_batch_for_class()`<br/>`sanitize_lab_filename()` | Buka Tab `[03 // KONTROL AKSES LAB]`, pilih Role & Template Master, klik tombol kuning *Buat Lab Untuk Semua Siswa*. Nama file otomatis disanitasi. |
| **Cannot load lab, invalid filename (20001)** | `server_app/app.py`<br/>`/opt/unetlab/html/devices/functions.php` | `sanitize_lab_filename()`<br/>`checkLabFilename()` | Terjadi karena nama file `.unl` mengandung titik (`.`) atau petik (`'`). Pastikan `sanitize_lab_filename()` aktif dan hapus karakter `.` & `'` pada nama file serta atribut `<lab name="...">`. |
| **Error 500 / `Unexpected token '<'` di Web Controller** | `/opt/pnet-controller/app.py` | `journalctl -u pnet-controller` | Cek traceback dengan `journalctl -u pnet-controller -n 50 --no-pager` dan validasi sintaks `python3 -m py_compile /opt/pnet-controller/app.py` (pastikan `import re` tersedia). |
| **Management (Cloud0) Dapat IP `/32` Bukan `/24`** | Modem/Router DHCP (`192.168.8.1`) | DHCP Isolation / PNETLab `NAT` | Perilaku *AP/Client Isolation* dari modem sumber. Solusi: set IP statik `/24` di MikroTik, matikan *AP Isolation* di modem, atau ganti ke Network Type **`NAT`** (`10.0.137.0/24`). |
| **Hapus Akun Massal (Bulk Delete Users)** | `server_app/app.py`<br/>`pnet_user_manager.py` | `api_users_delete_bulk()`<br/>`delete_users()` | Buka Tab `[04 // DAFTAR SISWA]`, centang siswa, atau klik tombol *Hapus via Daftar NISN*. Akun admin terlindungi otomatis. |
| **Hapus File Lab Terkait (.unl purge)** | `server_app/app.py` (line ~368) | `delete_associated_labs` | Aktifkan toggle switch merah *Hapus juga file lab (.unl) terkait dari server* saat melakukan penghapusan akun. |
| **Controller Web Port 14725 Mati / Error** | Linux Systemd | `pnet-controller.service` | Di terminal server: `systemctl restart pnet-controller` atau periksa `journalctl -u pnet-controller -f`. |
| **Format Kata Sandi Siswa (NISN vs Seragam)** | `server_app/app.py`<br/>`pnet_user_manager.py` | `pwd_mode == "nisn"`<br/>`hashlib.sha256()` | Pilihan: 1) Password sama dengan NISN (rekomendasi), atau 2) Sandi seragam (misal: `Siswa@123`). Password disimpan dalam bentuk hash SHA256. |
| **Monitoring RAM & Hypervisor (QEMU / IOL)** | `server_app/app.py` (line ~56) | `get_system_stats()` | Buka Tab `[01 // TELEMETRI SISTEM]` untuk melihat proses QEMU/IOL aktif beserta penggunaan CPU & RAM. |
| **Running Lab Sessions / Sesi Lab Aktif** | `server_app/app.py`<br/>`/opt/pnet-controller/session_manager.php` | `api_lab_sessions()` | Buka Tab `[05 // SESI LAB AKTIF]` untuk memantau sesi aktif per siswa beserta jumlah node running. |
| **Hentikan Node Siswa Tertentu (Stop Nodes)** | `server_app/app.py` | `api_lab_sessions_stop()` | Centang siswa tertentu di Tab 5, klik *STOP NODE TERPILIH* atau tombol *Stop* individual. Lab siswa lain tetap menyala normal. |
| **Tutup Sesi Lab Siswa Tertentu (Destroy Session)** | `server_app/app.py`<br/>`session_manager.php` | `api_lab_sessions_destroy()` | Centang siswa tertentu di Tab 5, klik *TUTUP SESI TERPILIH* atau tombol *Destroy* individual. Node & bridge dibersihkan; file `.unl` tetap utuh. |
| **Deploy / Update Kode ke Server** | `deploy_controller.py` | `upload_file()` | Jalankan `python deploy_controller.py` dari direktori proyek atau `sudo bash install.sh` langsung di server. |

---

## 2. Playbook 1: Pembuatan Akun Siswa Massal

### Melalui Antarmuka Web (Rekomendasi Utama)
1. Akses **[http://192.168.8.115:14725](http://192.168.8.115:14725)**.
2. Masukkan kata sandi Admin Web PNETLab Anda (otomatis diverifikasi terhadap database `pnetlab_db`).
3. Buka tab **`[02 // PEMBUATAN AKUN MASSAL]`**.
4. Pilih **Target Kelas (Role)**, misalnya `11 TKJ 2`.
   - *Sistem akan otomatis menampilkan workspace target: `/Lab Siswa/11 TKJ 2`.*
5. Pilih **Kebijakan Keamanan Kata Sandi**:
   - `Sesuai NISN`: Password setiap siswa otomatis sama dengan nomor NISN masing-masing.
   - `Sandi Seragam`: Masukkan satu kata sandi untuk semua siswa (misal: `Smk@2026`).
6. Tempelkan daftar nomor NISN siswa pada kotak teks (bisa dipisahkan oleh baris baru / enter, spasi, atau tanda koma).
7. Klik tombol **⚡ JALANKAN PEMBUATAN AKUN SEKARANG**.
8. Daftar akun yang berhasil dibuat beserta nomor Pod yang didapat akan langsung tampil pada tabel di sebelah kanan.

---

## 3. Playbook 2: Duplikasi Topologi Lab Otomatis Satu Kelas

Fungsi ini menyalin template master dari guru (misal `Lab Guru/Tester.unl`) menjadi lab individu untuk masing-masing siswa di kelas tersebut:

1. Buka tab **`[03 // KONTROL AKSES LAB (.UNL)]`**.
2. Pada panel atas bertanda kuning (**ORCHESTRATOR TOPOLOGI SATU KELAS**):
   - **Target Kelas**: Pilih kelas yang diinginkan (misal `11 TKJ 2`).
   - **Template Master Sumber**: Pilih template yang ingin disalin (misal `Tester (Lab Guru)`).
3. Klik tombol **⚡ BUAT LAB UNTUK SEMUA SISWA**.
4. Sistem akan:
   - Membuat salinan file dengan format nama `<Nama Siswa Bersih>.unl` (atau `<NISN>.unl` jika nama belum diisi). Tanda titik (`.`) dan petik (`'`) otomatis dibersihkan oleh `sanitize_lab_filename()` agar bebas error `20001` (contoh: `MOCH. BAMBANG...` $\rightarrow$ `MOCH BAMBANG....unl`).
   - Menghasilkan UUID baru untuk lab tersebut agar sesi tidak bentrok.
   - Mengunci hak akses sehingga:
     - **Who can Open?** $\rightarrow$ `Admin and Special users (<Pod Siswa>)`
     - **Who can Join?** $\rightarrow$ `Admin and Special users (<Pod Siswa>)`
     - **Who can Edit?** $\rightarrow$ `Admin and Special users (<Pod Siswa>)`
   - Menyimpan file langsung di folder `/opt/unetlab/labs/Lab Siswa/11 TKJ 2/`.
   - Menyetel kepemilikan file ke user web server (`chown www-data:www-data`).

---

## 4. Playbook 3: Penghapusan Akun & Pembersihan Storage

Jika semester atau ujian telah selesai dan akun siswa perlu dibersihkan:

1. Buka tab **`[04 // DAFTAR SISWA & HAPUS AKUN]`**.
2. Anda dapat memfilter tampilan berdasarkan kelas (Role).
3. Pilih siswa yang akan dihapus:
   - **Cara 1 (Checkbox)**: Centang satu-persatu atau centang `PILIH SEMUA`.
   - **Cara 2 (Tempel NISN)**: Klik tombol `📋 HAPUS VIA DAFTAR NISN` dan tempelkan daftar NISN yang ingin dihapus.
4. **Pembersihan File Lab**:
   - Jika ingin file `.unl` milik siswa tersebut ikut dihapus dari harddisk server, aktifkan toggle switch merah:  
     `[BAHAYA] Hapus juga file lab (.unl) terkait dari server`.
5. Klik **🗑️ HAPUS SISWA TERPILIH**.
6. Konfirmasi dialog peringatan. Akun siswa, sesi lab aktif di database, dan file `.unl` (jika dipilih) akan dibersihkan seketika.
   > **Proteksi Keamanan**: Akun admin (`role = 0`) otomatis diproteksi oleh sistem backend dan tidak akan pernah terhapus.

---

## 5. Playbook 4: Monitoring Sesi Lab Aktif & Kontrol Selektif Siswa

Jika server mengalami beban tinggi atau guru ingin menghentikan sesi lab beberapa siswa tanpa mengganggu siswa yang sedang presentasi atau menyelesaikan tugasnya:

1. Buka tab **`[05 // SESI LAB AKTIF]`**.
2. Anda akan melihat daftar seluruh siswa yang sedang membuka lab, nomor Pod, nama file `.unl`, jumlah node yang sedang menyala (`running_nodes / total_nodes`), dan status (`MENYALA` atau `IDLE`).
3. **Menghentikan / Menutup Sesi Individual**:
   - Klik tombol **🛑 Stop** pada baris siswa tertentu untuk menghentikan semua node router/switch siswa tersebut tanpa menutup labnya.
   - Klik tombol **⚡ Destroy** pada baris siswa tertentu untuk menutup sesi, mematikan node, membersihkan bridge jaringan, dan mengembalikan status ke idle. File master `.unl` milik siswa tetap aman di folder workspace.
4. **Menghentikan / Menutup Sesi Secara Selektif Massal**:
   - Beri tanda centang pada checkbox di sebelah kiri baris siswa yang ingin ditindak (misal 5 dari 30 siswa).
   - Tombol **🛑 STOP NODE TERPILIH** dan **⚡ TUTUP SESI TERPILIH** akan aktif.
   - Klik tombol tersebut dan konfirmasi.
   - *Siswa yang tidak dicentang (misalnya siswa yang sedang presentasi atau ujian) dipastikan tetap menyala normal tanpa sentuhan sedikit pun.*

---

## 6. Playbook 5: Perintah Darurat & Query MySQL Langsung

Jika server web tidak bisa dibuka atau Anda sedang berada di terminal SSH server PNETLab (`ssh PNET`):

### 1. Mengecek Status Akun Siswa di Database
```bash
mysql -u pnetlab -ppnetlab pnetlab_db -e "SELECT pod, username, name, role, folder, user_workspace FROM users WHERE role='2' LIMIT 10;"
```

### 2. Memperbaiki Seluruh Akun Kelas 11 TKJ 2 Sekaligus
```bash
mysql -u pnetlab -ppnetlab pnetlab_db -e "UPDATE users SET user_workspace = NULL, folder = '/Lab Siswa/11 TKJ 2' WHERE role='2';"
```

### 3. Mereset Token API Admin
```bash
mysql -u pnetlab -ppnetlab pnetlab_db -e "UPDATE users SET cookie='pnetlab_control_token_master', session=2147483647 WHERE username='admin';"
```

### 4. Mengubah Hak Akses Dokumen XML .unl Langsung via Python
```python
import xml.etree.ElementTree as ET

tree = ET.parse('/opt/unetlab/labs/Lab Siswa/11 TKJ 2/0096264818.unl')
root = tree.getroot()
root.attrib['author'] = '58'
root.attrib['openable'] = '2'
root.attrib['openable_emails'] = '58'
root.attrib['joinable'] = '2'
root.attrib['joinable_emails'] = '58'
root.attrib['editable'] = '2'
root.attrib['editable_emails'] = '58'
tree.write('/opt/unetlab/labs/Lab Siswa/11 TKJ 2/0096264818.unl', encoding='UTF-8', xml_declaration=True)
print("Updated!")
```

### 5. Memeriksa Node QEMU yang Membebani Server
```bash
ps -eo pid,user,%cpu,%mem,args | grep -E 'qemu-system|iol' | grep -v grep
```

