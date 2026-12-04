"""
PNETLab Interactive Control CLI
Aplikasi konsol untuk memonitor dan mengontrol PNETLab secara langsung
"""
import sys
import json
from pnet_controller import PnetController
from pnet_user_manager import PnetUserManager

def print_header(title):
    print("\n" + "=" * 60)
    print(f" {title}")
    print("=" * 60)

def main():
    print("[*] Inisialisasi PNETLab Controller...")
    ctrl = PnetController()
    if not ctrl.initialize():
        print("[!] Gagal menginisialisasi controller PNETLab.")
        return

    while True:
        print_header("PNETLab Control Panel (root@192.168.8.115)")
        print("1. Ringkasan Sistem (CPU, RAM, Disk, Uptime, Versi)")
        print("2. Daftar Semua Lab & Topologi")
        print("3. Detail Node Topologi Lab Tertentu")
        print("4. Daftar Pengguna & Siswa (Database)")
        print("5. Monitor Node/Proses VM yang Sedang Berjalan")
        print("6. Uji REST API Folders")
        print("7. Eksekusi Perintah Shell di PNETLab")
        print("8. Bulk User Generator (Buat Akun Siswa Massal)")
        print("0. Keluar")
        print("-" * 60)

        choice = input("Pilih menu [0-8]: ").strip()

        if choice == "0":
            print("[*] Menutup koneksi...")
            ctrl.close()
            break

        elif choice == "1":
            print_header("Ringkasan Metrik Sistem")
            dash = ctrl.get_dashboard_summary()
            metrics = dash["metrics"]
            print(f"Host PNETLab : {dash['host']}")
            print(f"Status       : {dash['status']}")
            print(f"Versi        : {metrics.get('version')}")
            print(f"Uptime       : {metrics.get('uptime')}")
            print(f"Load Average : {metrics.get('load_average')}")
            mem = metrics.get("memory", {})
            print(f"RAM          : Digunakan {mem.get('used_gb')} GB / {mem.get('total_gb')} GB ({mem.get('used_percent')}%) | Tersedia {mem.get('available_gb')} GB")
            disk = metrics.get("disk", {})
            print(f"Disk         : Digunakan {disk.get('used_gb')} GB / {disk.get('total_gb')} GB ({disk.get('used_percent')}) | Bebas {disk.get('free_gb')} GB")
            print(f"Total Lab    : {dash['counts']['total_labs']}")
            print(f"Total User   : {dash['counts']['total_users']} (Admin: {dash['counts']['admins']}, Guru: {dash['counts']['teachers']}, Siswa: {dash['counts']['students']})")

        elif choice == "2":
            print_header("Daftar File Lab (.unl)")
            labs = ctrl.list_all_labs()
            print(f"{'No':<4} {'Folder':<25} {'Nama Lab'}")
            print("-" * 60)
            for idx, lab in enumerate(labs, 1):
                f_name = lab['folder'] if lab['folder'] else "(Root)"
                print(f"{idx:<4} {f_name:<25} {lab['lab_name']}")

        elif choice == "3":
            labs = ctrl.list_all_labs()
            print("\nDaftar Lab:")
            for idx, lab in enumerate(labs, 1):
                print(f"[{idx}] {lab['relative_path']}")
            sel = input("\nPilih nomor lab: ").strip()
            if sel.isdigit() and 1 <= int(sel) <= len(labs):
                target = labs[int(sel)-1]["relative_path"]
                print(f"\n[*] Mengambil detail lab: {target}...")
                details = ctrl.get_lab_details(target)
                print(f"Nama Topologi : {details['name']}")
                print(f"Node Terpasang: {len(details['nodes'])}")
                print(f"Network Switch: {len(details['networks'])}")
                print("\nDetail Nodes:")
                for n in details['nodes']:
                    print(f" - [ID {n['id']}] {n['name']:<12} Template: {n['template']:<10} Image: {n['image']:<16} Console: {n['console']} (RAM: {n['ram']}MB)")
                    for iface in n['interfaces']:
                        print(f"     -> {iface['name']} terhubung ke Net ID {iface['network_id']}")

        elif choice == "4":
            print_header("Daftar Pengguna PNETLab")
            users = ctrl.db.get_users()
            print(f"{'Username':<18} {'Role':<10} {'Pod':<6} {'Mode':<8}")
            print("-" * 60)
            for u in users:
                offline_mode = "Offline" if u.get("offline") == "1" else "Online"
                print(f"{u['username']:<18} {u['role_name']:<10} {str(u.get('pod')):<6} {offline_mode:<8}")

        elif choice == "5":
            print_header("Proses Node Berjalan di Server")
            procs = ctrl.get_running_nodes_processes()
            if not procs:
                print("Tidak ada node QEMU/IOL yang sedang berjalan saat ini.")
            else:
                for p in procs:
                    print(f"PID: {p['pid']} | CPU: {p['cpu_percent']}% | RAM: {p['mem_percent']}%")
                    print(f"Command: {p['command']}\n")

        elif choice == "6":
            print_header("Uji REST API PNETLab")
            res = ctrl.api.list_folders()
            print(f"Status Code: {res.get('code')}")
            print(f"Response Status: {res.get('status')}")
            folders = res.get("data", {}).get("folders", [])
            labs = res.get("data", {}).get("labs", [])
            print(f"Folders ditemukan: {[f['name'] for f in folders]}")
            print(f"Labs ditemukan   : {[l['file'] for l in labs]}")

        elif choice == "7":
            cmd = input("\nMasukkan perintah shell Linux: ").strip()
            if cmd:
                res = ctrl.ssh.exec(cmd)
                if res["stdout"]:
                    print(f"\n[Output]:\n{res['stdout']}")
                if res["stderr"]:
                    print(f"\n[Error]:\n{res['stderr']}")

        elif choice == "8":
            import bulk_users
            bulk_users.main()

if __name__ == "__main__":
    main()

