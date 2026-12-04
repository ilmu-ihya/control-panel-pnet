"""
PNETLab User Management Tool
Tool interaktif untuk membuat dan menghapus akun siswa secara massal
"""
import sys
import csv
import os
from pnet_user_manager import PnetUserManager

def select_role(mgr: PnetUserManager):
    roles = mgr.get_roles()
    if not roles:
        print("[!] Tidak ada role yang ditemukan di PNETLab.")
        return None

    print("\n--- DAFTAR ROLE TERSEDIA (Role Management) ---")
    for r in roles:
        print(f"[{r['user_role_id']}] {r['user_role_name']} -> Workspace: {r['user_role_workspace']}")
    
    while True:
        choice = input("\nPilih ID Role (misal 2 untuk 11 TKJ 2): ").strip()
        for r in roles:
            if str(r["user_role_id"]) == choice:
                return r
        print("[!] Pilihan ID role tidak valid. Silakan coba lagi.")

def input_manual_list(prompt_text="Masukkan daftar NISN siswa"):
    print(f"\n{prompt_text}.")
    print("(Bisa pisahkan dengan baris baru, spasi, atau koma. Masukkan baris kosong dua kali untuk selesai)")
    lines = []
    while True:
        try:
            line = input()
            if not line.strip():
                if lines:
                    break
                else:
                    continue
            lines.append(line.strip())
        except EOFError:
            break

    raw_text = " ".join(lines).replace(",", " ").replace(";", " ")
    usernames = [u.strip() for u in raw_text.split() if u.strip()]
    return usernames

def bulk_create_flow(mgr: PnetUserManager):
    role = select_role(mgr)
    if not role:
        return
    role_id = int(role["user_role_id"])
    role_name = role["user_role_name"]
    workspace = role["user_role_workspace"]

    print(f"\n[✓] Role terpilih: [{role_id}] {role_name}")
    print(f"[✓] Target Workspace: {workspace}")

    print("\nPilih metode input siswa:")
    print("1. Ketik / Paste daftar NISN langsung")
    print("2. Impor dari file CSV (nisn, nama, password)")
    metode = input("Pilihan [1/2]: ").strip()

    users_to_add = []
    if metode == "2":
        filepath = input("\nMasukkan path file CSV (misal: siswa.csv): ").strip().strip('"').strip("'")
        if not os.path.exists(filepath):
            print(f"[!] File tidak ditemukan: {filepath}")
            return
        with open(filepath, mode="r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            for row in reader:
                if row and row[0].strip():
                    uname = row[0].strip()
                    name = row[1].strip() if len(row) > 1 else uname
                    pwd = row[2].strip() if len(row) > 2 else ""
                    users_to_add.append({"username": uname, "name": name, "password": pwd})
    else:
        unames = input_manual_list("Masukkan daftar NISN siswa yang akan dibuat")
        users_to_add = [{"username": u, "name": u} for u in unames]

    if not users_to_add:
        print("[!] Tidak ada data siswa yang valid untuk diproses.")
        return

    print("\nPilih kebijakan password:")
    print("1. Password sama dengan NISN / Username (Rekomendasi praktis)")
    print("2. Password seragam untuk semua siswa (misal: Siswa@123)")
    print("3. Password bawaan dari file CSV (jika ada)")
    pwd_choice = input("Pilihan [1/2/3]: ").strip()

    default_pwd = None
    if pwd_choice == "2":
        default_pwd = input("Masukkan password seragam: ").strip()
        while not default_pwd:
            default_pwd = input("Password tidak boleh kosong: ").strip()

    print("\n" + "=" * 65)
    print(f"PREVIEW: Akan membuat {len(users_to_add)} akun untuk Role '{role_name}'")
    print("=" * 65)
    for i, u in enumerate(users_to_add[:10], 1):
        pw_display = u.get("password") or default_pwd or "(Sama dengan NISN)"
        print(f"{i:<4} {u['username']:<18} {u['name'][:24]:<25} {pw_display}")
    if len(users_to_add) > 10:
        print(f"... dan {len(users_to_add) - 10} siswa lainnya.")

    confirm = input("\nLanjutkan pembuatan user ke database PNETLab? [y/N]: ").strip().lower()
    if confirm != "y":
        print("[*] Dibatalkan.")
        return

    print("\n[*] Sedang memproses pembuatan user ke database...")
    res = mgr.bulk_create_users(users_to_add, role_id=role_id, default_password=default_pwd)

    print("\n" + "=" * 65)
    print("HASIL PEMBUATAN AKUN:")
    print(f" - Berhasil Dibuat : {len(res['created'])} akun")
    print(f" - Dilewati (Ada) : {len(res['skipped'])} akun")
    print(f" - Error           : {len(res['errors'])} akun")
    print("=" * 65)

    if res["created"]:
        print("\nDAFTAR AKUN YANG BARU DIBUAT BESERTA POD:")
        for c in res["created"]:
            print(f" - {c['username']:<18} {c['name'][:24]:<25} Pod {c['pod']}")

def bulk_delete_flow(mgr: PnetUserManager):
    print("\n--- HAPUS AKUN SISWA MASSAL (BULK DELETE) ---")
    print("1. Hapus berdasarkan daftar NISN (Paste daftar NISN)")
    print("2. Hapus SEMUA siswa dalam satu Role / Kelas")
    choice = input("Pilihan [1/2]: ").strip()

    del_labs_prompt = input("Hapus juga file lab (.unl) terkait siswa-siswa ini? [y/N]: ").strip().lower()
    delete_labs = (del_labs_prompt == "y")

    if choice == "1":
        unames = input_manual_list("Masukkan daftar NISN siswa yang ingin DIHAPUS")
        if not unames:
            print("[!] Daftar NISN kosong.")
            return

        confirm = input(f"\nYAKIN ingin menghapus {len(unames)} akun siswa ini? [y/N]: ").strip().lower()
        if confirm != "y":
            print("[*] Dibatalkan.")
            return

        res = mgr.delete_users_by_usernames(unames, delete_labs=delete_labs)
        print(f"\n[✓] Berhasil menghapus {res['deleted_count']} akun siswa.")
        if res.get("deleted_files"):
            print(f"[✓] {len(res['deleted_files'])} file lab dibersihkan.")

    elif choice == "2":
        role = select_role(mgr)
        if not role:
            return
        role_id = int(role["user_role_id"])
        role_name = role["user_role_name"]

        users = mgr.get_users_by_role(role_id)
        if not users:
            print(f"[!] Tidak ada siswa di kelas '{role_name}'.")
            return

        print(f"\n[PERINGATAN] Anda akan menghapus SELURUH ({len(users)}) siswa di kelas '{role_name}'!")
        confirm = input("Ketik 'HAPUS' untuk konfirmasi penghapusan: ").strip()
        if confirm != "HAPUS":
            print("[*] Dibatalkan.")
            return

        res = mgr.delete_users_by_role(role_id, delete_labs=delete_labs)
        print(f"\n[✓] Berhasil menghapus {res['deleted_count']} akun dari kelas '{role_name}'.")
        if res.get("deleted_files"):
            print(f"[✓] {len(res['deleted_files'])} file lab dibersihkan.")

def main():
    mgr = PnetUserManager()
    while True:
        print("\n" + "=" * 65)
        print("   PNETLab User Management Tool")
        print("=" * 65)
        print("1. Buat Akun Siswa Massal (Bulk Create)")
        print("2. Hapus Akun Siswa Massal (Bulk Delete)")
        print("0. Keluar")
        print("-" * 65)

        opt = input("Pilih menu [0-2]: ").strip()
        if opt == "1":
            bulk_create_flow(mgr)
        elif opt == "2":
            bulk_delete_flow(mgr)
        elif opt == "0":
            break

if __name__ == "__main__":
    main()
