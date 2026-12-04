#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PNETLab Web Controller Service
Menyediakan antarmuka web di port 14725 untuk kontrol server, bulk user, lab permissions, dan bulk delete
"""
import os
import io
import re
import csv
import sys
import json
import time
import glob
import uuid
import hashlib
import subprocess
import xml.etree.ElementTree as ET
from flask import Flask, request, jsonify, render_template_string, session, redirect, url_for, send_from_directory, Response

app = Flask(__name__, static_folder="/opt/pnet-controller/static")
app.secret_key = "pnetlab_secret_key_14725_controller"

@app.after_request
def add_cache_busting_headers(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

DB_USER = os.getenv("PNET_DB_USER", "pnetlab")
DB_PASS = os.getenv("PNET_DB_PASS", "pnetlab")
DB_NAME = os.getenv("PNET_DB_NAME", "pnetlab_db")
LABS_DIR = os.getenv("LABS_DIR", "/opt/unetlab/labs")
ADMIN_PASS = os.getenv("ADMIN_PASS", "")  # Opsional; default otomatis verifikasi ke pnetlab_db

# ----------------- DATABASE HELPERS -----------------

def run_query(sql):
    cmd = ["mysql", "-u", DB_USER, f"-p{DB_PASS}", DB_NAME, "-e", sql, "--batch", "--raw"]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)
    
    lines = res.stdout.strip().split("\n")
    if not lines or lines == ['']:
        return []
    
    headers = lines[0].split("\t")
    rows = []
    for line in lines[1:]:
        if not line.strip():
            continue
        vals = line.split("\t")
        row = {headers[i]: vals[i] if i < len(vals) else None for i in range(len(headers))}
        rows.append(row)
    return rows

def run_execute(sql):
    cmd = ["mysql", "-u", DB_USER, f"-p{DB_PASS}", DB_NAME, "-e", sql]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return res.returncode == 0

# ----------------- SYSTEM STATS -----------------

def get_system_stats():
    mem_total, mem_used, mem_free = 0, 0, 0
    try:
        with open("/proc/meminfo", "r") as f:
            lines = f.readlines()
        mem_data = {}
        for l in lines:
            parts = l.split(":")
            if len(parts) == 2:
                mem_data[parts[0].strip()] = int(parts[1].replace("kB", "").strip())
        mem_total = round(mem_data.get("MemTotal", 0) / (1024 * 1024), 2)
        mem_avail = round(mem_data.get("MemAvailable", 0) / (1024 * 1024), 2)
        mem_used = round(mem_total - mem_avail, 2)
    except Exception:
        pass

    disk_total, disk_used, disk_avail, disk_pct = 0, 0, 0, "0%"
    try:
        st = os.statvfs("/")
        total_b = st.f_blocks * st.f_frsize
        free_b = st.f_bavail * st.f_frsize
        used_b = total_b - free_b
        disk_total = round(total_b / (1024**3), 2)
        disk_used = round(used_b / (1024**3), 2)
        disk_avail = round(free_b / (1024**3), 2)
        disk_pct = f"{round((used_b / total_b) * 100)}%"
    except Exception:
        pass

    uptime_str = ""
    try:
        res = subprocess.run(["uptime", "-p"], stdout=subprocess.PIPE, universal_newlines=True)
        uptime_str = res.stdout.strip()
    except Exception:
        pass

    version_str = "5.3.11"
    try:
        with open("/opt/unetlab/version", "r") as f:
            version_str = f.read().strip()
    except Exception:
        pass

    procs = []
    try:
        res = subprocess.run("ps -eo pid,user,%cpu,%mem,args | grep -E 'qemu-system|iol|dynamips' | grep -v grep", 
                             shell=True, stdout=subprocess.PIPE, universal_newlines=True)
        for line in res.stdout.strip().split("\n"):
            if line.strip():
                p = line.split(maxsplit=4)
                if len(p) >= 5:
                    procs.append({"pid": p[0], "user": p[1], "cpu": p[2], "mem": p[3], "cmd": p[4][:80]})
    except Exception:
        pass

    return {
        "version": version_str,
        "uptime": uptime_str,
        "memory": {"total_gb": mem_total, "used_gb": mem_used, "available_gb": mem_avail},
        "disk": {"total_gb": disk_total, "used_gb": disk_used, "free_gb": disk_avail, "percent": disk_pct},
        "running_nodes": procs,
        "running_count": len(procs)
    }

# ----------------- LAB PERMISSIONS -----------------

def parse_lab_permissions(filepath):
    try:
        tree = ET.parse(filepath)
        root = tree.getroot()
        return {
            "file": os.path.basename(filepath),
            "relative_path": os.path.relpath(filepath, LABS_DIR),
            "name": root.attrib.get("name", ""),
            "author": root.attrib.get("author", ""),
            "openable": root.attrib.get("openable", "0"),
            "openable_emails": root.attrib.get("openable_emails", ""),
            "joinable": root.attrib.get("joinable", "0"),
            "joinable_emails": root.attrib.get("joinable_emails", ""),
            "editable": root.attrib.get("editable", "0"),
            "editable_emails": root.attrib.get("editable_emails", "")
        }
    except Exception as e:
        return {"file": os.path.basename(filepath), "error": str(e)}

def set_lab_permissions(filepath, pod_id, open_mode="2", join_mode="2", edit_mode="2"):
    pod_str = str(pod_id).strip()
    tree = ET.parse(filepath)
    root = tree.getroot()

    root.attrib["author"] = pod_str
    root.attrib["openable"] = str(open_mode)
    root.attrib["openable_emails"] = pod_str if open_mode == "2" else ""
    root.attrib["joinable"] = str(join_mode)
    root.attrib["joinable_emails"] = pod_str if join_mode == "2" else ""
    root.attrib["editable"] = str(edit_mode)
    root.attrib["editable_emails"] = pod_str if edit_mode == "2" else ""

    tree.write(filepath, encoding="UTF-8", xml_declaration=True)
    return True

# ----------------- WEB ROUTES & APIS -----------------

def verify_admin_password(pwd):
    """Verifikasi password admin langsung terhadap hash SHA-256 akun role='0' di pnetlab_db."""
    if not pwd:
        return False
    if ADMIN_PASS and pwd == ADMIN_PASS:
        return "admin"
    try:
        pwd_hash = hashlib.sha256(pwd.encode("utf-8")).hexdigest()
        rows = run_query("SELECT username, password FROM users WHERE role='0' AND (user_status IS NULL OR user_status=1);")
        for r in rows:
            if (r.get("password") or "").strip().lower() == pwd_hash.lower():
                return r.get("username") or "admin"
    except Exception:
        pass
    return False

@app.route("/login", methods=["GET", "POST"])
def login_page():
    msg = ""
    if request.method == "POST":
        pwd = request.form.get("password", "")
        auth_user = verify_admin_password(pwd)
        if auth_user:
            session["logged_in"] = True
            session["admin_user"] = auth_user
            return redirect(url_for("index_page"))
        else:
            msg = "Password salah! Silakan gunakan password admin Web PNETLab Anda."
    return render_template_string(HTML_LOGIN, msg=msg)

@app.route("/logout")
def logout():
    session.pop("logged_in", None)
    return redirect(url_for("login_page"))

@app.before_request
def require_login():
    if not session.get("logged_in"):
        if request.endpoint not in ["login_page", "static", "favicon"] and not request.path.startswith("/api/") and not request.path.startswith("/static/"):
            return redirect(url_for("login_page"))

@app.route("/favicon.ico")
def favicon():
    return "", 204

@app.route("/")
def index_page():
    return render_template_string(HTML_DASHBOARD)

# --- APIs ---

@app.route("/api/overview")
def api_overview():
    stats = get_system_stats()
    roles = run_query("SELECT user_role_id, user_role_name, user_role_workspace FROM user_roles ORDER BY user_role_id ASC;")
    users_count = run_query("SELECT COUNT(*) as total, SUM(role='2') as students, SUM(role='1') as teachers, SUM(role='0') as admins FROM users;")[0]
    all_labs = glob.glob(f"{LABS_DIR}/**/*.unl", recursive=True)

    date_row = run_query("SELECT DATE_FORMAT(CURDATE(), '%Y-%m-%d') as today_date;")
    active_date = date_row[0].get("today_date") if date_row else time.strftime("%Y-%m-%d")

    today_logins = run_query("""
        SELECT
            u.pod,
            u.username,
            u.name,
            u.role,
            u.ip,
            u.online_time,
            FROM_UNIXTIME(u.online_time, '%H:%i:%s') as login_time_str,
            CASE WHEN u.session IS NOT NULL AND u.session > UNIX_TIMESTAMP() AND u.cookie IS NOT NULL AND u.cookie != '' THEN 1 ELSE 0 END as is_online,
            u.lab_session,
            ur.user_role_name,
            ls.lab_session_path
        FROM users u
        LEFT JOIN user_roles ur ON ur.user_role_id = u.role
        LEFT JOIN lab_sessions ls ON ls.lab_session_id = u.lab_session
        WHERE u.role != '0'
          AND u.online_time IS NOT NULL
          AND DATE(FROM_UNIXTIME(u.online_time)) = CURDATE()
        ORDER BY u.online_time DESC;
    """)
    for item in today_logins:
        p = item.get("lab_session_path")
        item["lab_filename"] = os.path.basename(p) if p and p != "NULL" else ""

    return jsonify({
        "success": True,
        "stats": stats,
        "roles": roles,
        "active_date": active_date,
        "today_logins": today_logins,
        "counts": {
            "total_users": users_count.get("total", 0),
            "students": users_count.get("students", 0),
            "teachers": users_count.get("teachers", 0),
            "admins": users_count.get("admins", 0),
            "total_labs": len(all_labs),
            "today_logins": len(today_logins)
        }
    })

@app.route("/api/roles")
def api_roles():
    roles = run_query("SELECT user_role_id, user_role_name, user_role_workspace, user_role_note FROM user_roles ORDER BY user_role_id ASC;")
    return jsonify({"success": True, "roles": roles})

@app.route("/api/role-summary")
def api_role_summary():
    role_id = request.args.get("role_id", "2")
    role_res = run_query(f"SELECT * FROM user_roles WHERE user_role_id='{role_id}';")
    if not role_res:
        return jsonify({"success": False, "message": "Role tidak ditemukan"}), 404

    role = role_res[0]
    workspace = "/" + role.get("user_role_workspace", "").strip("/")
    students = run_query(f"SELECT pod, username, name FROM users WHERE role='{role_id}' ORDER BY pod ASC;")

    target_dir = os.path.join(LABS_DIR, workspace.strip("/"))
    existing_files = []
    if os.path.exists(target_dir):
        existing_files = [os.path.basename(f) for f in glob.glob(f"{target_dir}/*.unl")]

    return jsonify({
        "success": True,
        "role_id": role_id,
        "role_name": role.get("user_role_name"),
        "workspace": workspace,
        "student_count": len(students),
        "students": students,
        "existing_labs_count": len(existing_files),
        "existing_labs": existing_files
    })

@app.route("/api/templates")
def api_templates():
    templates = []
    guru_labs = glob.glob(f"{LABS_DIR}/Lab Guru/*.unl")
    for f in guru_labs:
        rel = os.path.relpath(f, LABS_DIR)
        templates.append({"path": rel, "name": os.path.basename(f).replace(".unl", "") + " (Lab Guru)"})
    
    root_labs = glob.glob(f"{LABS_DIR}/*.unl")
    for f in root_labs:
        rel = os.path.relpath(f, LABS_DIR)
        templates.append({"path": rel, "name": os.path.basename(f).replace(".unl", "") + " (Root)"})
        
    return jsonify({"success": True, "templates": templates})

@app.route("/api/users")
def api_users():
    role_id = request.args.get("role_id")
    if role_id:
        sql = f"SELECT pod, username, name, email, role, folder, offline, user_status FROM users WHERE role='{role_id}' ORDER BY pod ASC;"
    else:
        sql = "SELECT pod, username, name, email, role, folder, offline, user_status FROM users ORDER BY role ASC, pod ASC;"
    users = run_query(sql)
    return jsonify({"success": True, "users": users})

def get_or_create_role_by_name(class_name):
    """Cari role berdasarkan nama kelas (case-insensitive), atau buat baru jika belum ada."""
    clean_cls = re.sub(r'[<>:"/\\|?*]', '', str(class_name or '')).strip()
    if not clean_cls:
        return None, None
    safe_cls = clean_cls.replace("'", "''")
    existing = run_query(f"SELECT user_role_id, user_role_name, user_role_workspace FROM user_roles WHERE LOWER(user_role_name) = LOWER('{safe_cls}') LIMIT 1;")
    if existing:
        ws = "/" + (existing[0].get("user_role_workspace") or f"/Lab Siswa/{clean_cls}").strip("/")
        return existing[0]["user_role_id"], ws

    ws = f"/Lab Siswa/{clean_cls}"
    safe_ws = ws.replace("'", "''")
    if run_execute(f"INSERT INTO user_roles (user_role_name, user_role_workspace) VALUES ('{safe_cls}', '{safe_ws}');"):
        created_role = run_query(f"SELECT user_role_id, user_role_workspace FROM user_roles WHERE LOWER(user_role_name) = LOWER('{safe_cls}') ORDER BY user_role_id DESC LIMIT 1;")
        if created_role:
            target_dir = os.path.join(LABS_DIR, ws.strip("/"))
            try:
                os.makedirs(target_dir, exist_ok=True)
                subprocess.run(["chown", "-R", "www-data:www-data", target_dir])
            except Exception:
                pass
            return created_role[0]["user_role_id"], ws
    return None, None

@app.route("/api/users/template-csv")
def api_users_template_csv():
    csv_content = (
        "nisn,nama,jenis_kelamin,kelas\n"
        "0103689055,Dimas Arul Dinansyah,L,11 TKJ 2\n"
        "0097650577,Aliyyu Dita Shahibarani,P,11 TKJ 2\n"
        "0101167010,Ziskind Akylahara,L,11 TKJ 1\n"
    )
    return Response(
        csv_content,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=template_upload_siswa.csv"}
    )

@app.route("/api/users/parse-csv", methods=["POST"])
def api_users_parse_csv():
    data = request.json or {}
    raw_csv = data.get("csv_text", "")
    if not raw_csv or not raw_csv.strip():
        return jsonify({"success": False, "message": "Isi file CSV kosong"}), 400

    # Strip UTF-8 BOM jika ada
    raw_csv = raw_csv.lstrip("\ufeff").strip()
    lines = [ln for ln in raw_csv.splitlines() if ln.strip()]
    if not lines:
        return jsonify({"success": False, "message": "Tidak ada baris data pada CSV"}), 400

    # Deteksi delimiter (, atau ; atau tab) dari baris pertama
    first_line = lines[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    if first_line.count("\t") > max(first_line.count(","), first_line.count(";")):
        delimiter = "\t"

    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return jsonify({"success": False, "message": "Format CSV tidak valid"}), 400

    # Deteksi header
    header_raw = [c.strip().lower().replace("_", " ") for c in rows[0]]
    has_header = any(k in header_raw for k in ["nisn", "username", "nama", "nama siswa", "kelas", "jenis kelamin", "jk"])

    idx_nisn, idx_nama, idx_jk, idx_kelas = 0, 1, 2, 3
    data_rows = rows[1:] if has_header else rows

    if has_header:
        for i, col in enumerate(header_raw):
            if col in ["nisn", "username", "no induk", "nis"]:
                idx_nisn = i
            elif col in ["nama", "nama siswa", "nama lengkap", "name"]:
                idx_nama = i
            elif col in ["jenis kelamin", "jk", "gender", "kelamin", "l/p"]:
                idx_jk = i
            elif col in ["kelas", "rombel", "role", "nama kelas"]:
                idx_kelas = i

    parsed = []
    for r in data_rows:
        if not r or all(not c.strip() for c in r):
            continue
        nisn = r[idx_nisn].strip() if idx_nisn < len(r) else ""
        nama = r[idx_nama].strip() if idx_nama < len(r) else ""
        jk = r[idx_jk].strip().upper() if idx_jk < len(r) else ""
        kelas = r[idx_kelas].strip() if idx_kelas < len(r) else ""

        if not nisn:
            continue
        if not nama:
            nama = nisn
        if jk in ["LAKI-LAKI", "LAKI LAKI", "PRIA", "MALE"]:
            jk = "L"
        elif jk in ["PEREMPUAN", "WANITA", "FEMALE"]:
            jk = "P"

        parsed.append({
            "nisn": nisn,
            "username": nisn,
            "name": nama,
            "jenis_kelamin": jk,
            "kelas": kelas
        })

    if not parsed:
        return jsonify({"success": False, "message": "Tidak ditemukan baris siswa dengan NISN valid di CSV"}), 400

    return jsonify({"success": True, "count": len(parsed), "students": parsed})

@app.route("/api/users/bulk", methods=["POST"])
def api_users_bulk():
    data = request.json or {}
    role_id = data.get("role_id")
    raw_users = data.get("users", [])
    default_pwd = data.get("default_password", "")
    pwd_mode = data.get("password_mode", "nisn")
    auto_create_role = data.get("auto_create_role", True)

    default_ws = "/Lab Siswa"
    default_role_name = ""
    if role_id:
        role_res = run_query(f"SELECT * FROM user_roles WHERE user_role_id='{role_id}';")
        if role_res:
            default_ws = "/" + (role_res[0].get("user_role_workspace") or "/Lab Siswa").strip("/")
            default_role_name = role_res[0].get("user_role_name") or ""
        else:
            return jsonify({"success": False, "message": "Role tidak ditemukan"}), 404
    elif not raw_users:
        return jsonify({"success": False, "message": "Role ID harus dipilih"}), 400

    created = []
    skipped = []
    role_cache = {}

    for item in raw_users:
        if isinstance(item, str):
            uname = item.strip()
            name = uname
            gender = ""
            item_kelas = ""
            pwd = uname if pwd_mode == "nisn" else default_pwd
        else:
            uname = str(item.get("username") or item.get("nisn") or "").strip()
            name = str(item.get("name") or item.get("nama") or uname).strip()
            gender = str(item.get("jenis_kelamin") or item.get("gender") or "").strip()
            item_kelas = str(item.get("kelas") or "").strip()
            if pwd_mode == "nisn":
                pwd = uname
            elif pwd_mode == "uniform":
                pwd = default_pwd
            else:
                pwd = item.get("password") or default_pwd or uname

        if not uname:
            continue

        target_role_id = role_id
        target_ws = default_ws
        target_kelas = default_role_name

        if item_kelas:
            ckey = item_kelas.lower()
            if ckey in role_cache:
                target_role_id, target_ws = role_cache[ckey]
            elif auto_create_role:
                rid, rws = get_or_create_role_by_name(item_kelas)
                if rid:
                    target_role_id, target_ws = rid, rws
                    role_cache[ckey] = (rid, rws)
            target_kelas = item_kelas

        if not target_role_id:
            skipped.append({"username": uname, "reason": "Role/Kelas tidak ditentukan"})
            continue

        safe_user = uname.replace("'", "''")
        exists = run_query(f"SELECT pod FROM users WHERE username='{safe_user}';")
        if exists:
            skipped.append({"username": uname, "reason": "Username sudah ada"})
            continue

        pwd_hash = hashlib.sha256(pwd.encode("utf-8")).hexdigest()
        safe_name = name.replace("'", "''")
        safe_folder = target_ws.replace("'", "''")
        safe_note = f"JK: {gender}".replace("'", "''") if gender else ""

        sql = f"""
        INSERT INTO users (username, password, name, role, folder, user_workspace, offline, user_status, expiration, note)
        VALUES ('{safe_user}', '{pwd_hash}', '{safe_name}', '{target_role_id}', '{safe_folder}', NULL, 1, 1, -1, '{safe_note}');
        """
        if run_execute(sql):
            pod_res = run_query(f"SELECT pod FROM users WHERE username='{safe_user}';")
            new_pod = pod_res[0]["pod"] if pod_res else None
            created.append({
                "username": uname,
                "name": name,
                "jenis_kelamin": gender,
                "kelas": target_kelas,
                "pod": new_pod,
                "password": pwd
            })

    return jsonify({
        "success": True,
        "created_count": len(created),
        "skipped_count": len(skipped),
        "created": created,
        "skipped": skipped
    })

@app.route("/api/users/delete-bulk", methods=["POST"])
def api_users_delete_bulk():
    data = request.json or {}
    pod_ids = data.get("pod_ids", [])
    usernames = data.get("usernames", [])
    delete_labs = bool(data.get("delete_labs", False))

    where_clauses = []
    if pod_ids:
        safe_pods = [str(int(p)) for p in pod_ids if str(p).isdigit()]
        if safe_pods:
            where_clauses.append(f"pod IN ({','.join(safe_pods)})")
    if usernames:
        safe_unames = []
        for u in usernames:
            if str(u).strip():
                clean_u = str(u).replace("'", "''").strip()
                safe_unames.append(f"'{clean_u}'")
        if safe_unames:
            where_clauses.append(f"username IN ({','.join(safe_unames)})")

    if not where_clauses:
        return jsonify({"success": False, "message": "Pilih atau masukkan minimal 1 user untuk dihapus"}), 400

    full_cond = f"({' OR '.join(where_clauses)}) AND role != '0'"
    targets = run_query(f"SELECT pod, username, name, folder FROM users WHERE {full_cond};")
    if not targets:
        return jsonify({"success": False, "message": "Tidak ada user yang ditemukan untuk dihapus (Akun Admin diproteksi)"}), 404

    target_pods = [str(t["pod"]) for t in targets]
    pods_sql = ",".join(target_pods)

    run_execute(f"DELETE FROM lab_sessions WHERE lab_session_pod IN ({pods_sql});")
    run_execute(f"DELETE FROM users WHERE pod IN ({pods_sql});")

    deleted_files = []
    if delete_labs:
        for t in targets:
            uname = t.get("username")
            name = t.get("name")
            folder = (t.get("folder") or "").strip("/")
            candidates = [f"{uname}.unl"]
            if name and name != "NULL":
                candidates.append(f"{name}.unl")
            for c in candidates:
                fpath = os.path.join(LABS_DIR, folder, c)
                if os.path.exists(fpath):
                    try:
                        os.remove(fpath)
                        deleted_files.append(f"{folder}/{c}")
                    except Exception:
                        pass

    return jsonify({
        "success": True,
        "deleted_count": len(targets),
        "deleted_users": targets,
        "deleted_files": deleted_files
    })

@app.route("/api/labs/by-role")
def api_labs_by_role():
    role_id = request.args.get("role_id", "2")
    role_res = run_query(f"SELECT * FROM user_roles WHERE user_role_id='{role_id}';")
    if not role_res:
        return jsonify({"success": False, "message": "Role tidak valid"}), 400
    
    workspace = role_res[0].get("user_role_workspace", "").strip("/")
    target_dir = os.path.join(LABS_DIR, workspace)

    labs = []
    if os.path.exists(target_dir):
        files = glob.glob(f"{target_dir}/*.unl")
        for f in files:
            labs.append(parse_lab_permissions(f))

    students = run_query(f"SELECT pod, username, name FROM users WHERE role='{role_id}' ORDER BY pod ASC;")

    return jsonify({
        "success": True,
        "workspace": workspace,
        "labs": labs,
        "students": students
    })

@app.route("/api/labs/set-permission", methods=["POST"])
def api_set_lab_permission():
    data = request.json or {}
    rel_path = data.get("relative_path", "").strip("/")
    pod_id = data.get("pod_id")
    open_mode = data.get("open_mode", "2")
    join_mode = data.get("join_mode", "2")
    edit_mode = data.get("edit_mode", "2")

    full_path = os.path.join(LABS_DIR, rel_path)
    if not os.path.exists(full_path):
        return jsonify({"success": False, "message": "File lab tidak ditemukan"}), 404

    try:
        set_lab_permissions(full_path, pod_id, open_mode, join_mode, edit_mode)
        updated = parse_lab_permissions(full_path)
        return jsonify({"success": True, "lab": updated})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

def sanitize_lab_filename(name):
    """
    Sanitasi nama file dan atribut name lab agar sesuai regex native PNETLab:
    ^[A-Za-z0-9_\s-]+\.unl$
    Menghilangkan tanda titik, petik, dan karakter spesial lainnya agar bebas error 20001.
    """
    if not name:
        return "Lab"
    clean = str(name).replace('"', '').replace('/', '').replace('\\', '')
    clean = clean.replace("'", "").replace(".", "")
    clean = re.sub(r'[^A-Za-z0-9_\s-]', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean or "Lab"

@app.route("/api/labs/clone-for-student", methods=["POST"])
def api_clone_lab_for_student():
    data = request.json or {}
    template_rel_path = data.get("template_path", "Lab Guru/Tester.unl").strip("/")
    student_name = data.get("student_name", "").strip()
    pod_id = data.get("pod_id")
    target_folder = data.get("target_folder", "Lab Siswa/11 TKJ 2").strip("/")

    if student_name.endswith(".unl"):
        student_name = student_name[:-4].strip()

    if not student_name or not pod_id:
        return jsonify({"success": False, "message": "Nama siswa dan Pod ID diperlukan"}), 400

    source_path = os.path.join(LABS_DIR, template_rel_path)
    if not os.path.exists(source_path):
        return jsonify({"success": False, "message": f"Template sumber '{template_rel_path}' tidak ditemukan di server"}), 404

    clean_student_name = sanitize_lab_filename(student_name)
    dest_dir = os.path.join(LABS_DIR, target_folder)
    os.makedirs(dest_dir, exist_ok=True)

    dest_file = os.path.join(dest_dir, f"{clean_student_name}.unl")

    try:
        tree = ET.parse(source_path)
        root = tree.getroot()

        root.attrib["id"] = str(uuid.uuid4())
        root.attrib["name"] = clean_student_name
        root.attrib["author"] = str(pod_id)
        root.attrib["openable"] = "2"
        root.attrib["openable_emails"] = str(pod_id)
        root.attrib["joinable"] = "2"
        root.attrib["joinable_emails"] = str(pod_id)
        root.attrib["editable"] = "2"
        root.attrib["editable_emails"] = str(pod_id)

        tree.write(dest_file, encoding="UTF-8", xml_declaration=True)
        os.chmod(dest_file, 0o644)
        subprocess.run(["chown", "www-data:www-data", dest_file])

        run_execute(f"UPDATE users SET name='{student_name}' WHERE pod='{pod_id}';")

        return jsonify({
            "success": True,
            "created_file": f"{target_folder}/{clean_student_name}.unl",
            "pod_id": pod_id
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/labs/clone-batch-for-class", methods=["POST"])
def api_clone_batch_for_class():
    data = request.json or {}
    role_id = data.get("role_id", "2")
    template_rel_path = data.get("template_path", "Lab Guru/Tester.unl").strip("/")

    role_res = run_query(f"SELECT * FROM user_roles WHERE user_role_id='{role_id}';")
    if not role_res:
        return jsonify({"success": False, "message": "Role tidak ditemukan"}), 404

    raw_ws = role_res[0].get("user_role_workspace", "").strip("/")
    workspace = raw_ws
    source_path = os.path.join(LABS_DIR, template_rel_path)
    if not os.path.exists(source_path):
        return jsonify({"success": False, "message": f"Template '{template_rel_path}' tidak ditemukan"}), 404

    students = run_query(f"SELECT pod, username, name FROM users WHERE role='{role_id}' ORDER BY pod ASC;")
    dest_dir = os.path.join(LABS_DIR, workspace)
    os.makedirs(dest_dir, exist_ok=True)

    created = []
    skipped = []

    for s in students:
        p_id = s.get("pod")
        s_name = s.get("name")
        if not s_name or s_name == "NULL" or not s_name.strip():
            s_name = s.get("username")
        s_name = s_name.strip()
        clean_s_name = sanitize_lab_filename(s_name)
        
        dest_file = os.path.join(dest_dir, f"{clean_s_name}.unl")
        alt_dest_file = os.path.join(dest_dir, f"{s.get('username')}.unl")
        
        if os.path.exists(dest_file):
            skipped.append({"name": s_name, "pod": p_id, "file": f"{clean_s_name}.unl", "reason": "sudah ada"})
            continue
        if os.path.exists(alt_dest_file):
            skipped.append({"name": s_name, "pod": p_id, "file": f"{s.get('username')}.unl", "reason": "sudah ada"})
            continue

        try:
            tree = ET.parse(source_path)
            root = tree.getroot()

            root.attrib["id"] = str(uuid.uuid4())
            root.attrib["name"] = clean_s_name
            root.attrib["author"] = str(p_id)
            root.attrib["openable"] = "2"
            root.attrib["openable_emails"] = str(p_id)
            root.attrib["joinable"] = "2"
            root.attrib["joinable_emails"] = str(p_id)
            root.attrib["editable"] = "2"
            root.attrib["editable_emails"] = str(p_id)

            tree.write(dest_file, encoding="UTF-8", xml_declaration=True)
            os.chmod(dest_file, 0o644)
            subprocess.run(["chown", "www-data:www-data", dest_file])
            created.append({"name": s_name, "pod": p_id, "file": f"{clean_s_name}.unl", "path": f"{workspace}/{clean_s_name}.unl"})
        except Exception as e:
            skipped.append({"name": s_name, "pod": p_id, "file": f"{clean_s_name}.unl", "reason": f"Error: {str(e)}"})

    return jsonify({
        "success": True,
        "workspace": "/" + workspace,
        "created_count": len(created),
        "skipped_count": len(skipped),
        "created": created,
        "skipped": skipped
    })

# ----------------- LAB SESSIONS CONTROLLER -----------------

SESSION_MANAGER_PHP_PATH = "/opt/pnet-controller/session_manager.php"

def ensure_session_manager_php():
    code = """<?php
require_once '/opt/unetlab/html/includes/init.php';

$action = isset($argv[1]) ? $argv[1] : '';
$session_id = isset($argv[2]) ? intval($argv[2]) : 0;

if (!$session_id) {
    echo json_encode(['result' => false, 'message' => 'Invalid session ID']);
    exit(1);
}

$labsession = getLabFromSession($session_id);
if (!$labsession) {
    if ($action == 'destroy') {
        $res = destroyBrokenLabSession($session_id);
        echo json_encode($res);
        exit(0);
    }
    echo json_encode(['result' => false, 'message' => 'Lab session not found']);
    exit(1);
}

try {
    $tenant = $labsession['lab_session_pod'];
    $path = BASE_LAB . $labsession['lab_session_path'];
    
    if ($action == 'stop') {
        try {
            $lab = new Lab($path, $tenant, $session_id);
            $res = stopLabSession($lab);
        } catch (Exception $e) {
            $res = ['result' => true, 'message' => 'Nodes stopped (fallback)'];
        }
        echo json_encode($res);
    } else if ($action == 'destroy') {
        try {
            $lab = new Lab($path, $tenant, $session_id);
            $res = destroyLabSession($lab);
        } catch (Exception $e) {
            $res = destroyBrokenLabSession($session_id);
        }
        echo json_encode($res);
    } else {
        echo json_encode(['result' => false, 'message' => 'Unknown action: ' . $action]);
    }
} catch (Exception $ex) {
    echo json_encode(['result' => false, 'message' => $ex->getMessage()]);
}
"""
    if not os.path.exists(SESSION_MANAGER_PHP_PATH):
        try:
            with open(SESSION_MANAGER_PHP_PATH, "w") as f:
                f.write(code)
            os.chmod(SESSION_MANAGER_PHP_PATH, 0o755)
        except Exception:
            pass

def exec_session_action(action, session_id):
    ensure_session_manager_php()
    cmd = ["php", SESSION_MANAGER_PHP_PATH, action, str(session_id)]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    try:
        return json.loads(res.stdout.strip())
    except Exception:
        return {"result": False, "message": res.stdout or res.stderr}

@app.route("/api/lab-sessions")
def api_lab_sessions():
    role_id = request.args.get("role_id")
    where_sql = f"WHERE u.role = '{role_id}'" if role_id else ""
    sql = f"""
    SELECT 
        ls.lab_session_id,
        ls.lab_session_lid,
        ls.lab_session_pod,
        ls.lab_session_path,
        ls.lab_session_running,
        ls.lab_session_joined,
        u.username,
        u.name as student_name,
        u.role,
        u.ip,
        u.online_time,
        FROM_UNIXTIME(u.online_time, '%d/%m %H:%i') as last_online_str,
        CASE WHEN u.session IS NOT NULL AND u.session > UNIX_TIMESTAMP() AND u.cookie IS NOT NULL AND u.cookie != '' THEN 1 ELSE 0 END as is_user_online,
        ur.user_role_name,
        (SELECT COUNT(*) FROM node_sessions ns WHERE ns.node_session_lab = ls.lab_session_id) as total_nodes,
        (SELECT COUNT(*) FROM node_sessions ns WHERE ns.node_session_lab = ls.lab_session_id AND ns.node_session_running = 1) as running_nodes
    FROM lab_sessions ls
    LEFT JOIN users u ON u.pod = ls.lab_session_pod
    LEFT JOIN user_roles ur ON ur.user_role_id = u.role
    {where_sql}
    ORDER BY ls.lab_session_id DESC;
    """
    sessions = run_query(sql)
    for s in sessions:
        r_nodes = int(s.get("running_nodes") or 0)
        pnet_running = int(s.get("lab_session_running") or 0)
        s["is_running"] = (r_nodes > 0 or pnet_running > 0)
        s["status_label"] = "MENYALA" if s["is_running"] else "IDLE / TERHENTI"
        s["filename"] = os.path.basename(s.get("lab_session_path") or "")
        s["is_user_online"] = (str(s.get("is_user_online")) == "1")

    role_filter_active = f"AND u.role = '{role_id}'" if role_id else ""
    active_users = run_query(f"""
        SELECT
            u.pod,
            u.username,
            u.name as student_name,
            u.role,
            u.ip,
            u.online_time,
            FROM_UNIXTIME(u.online_time, '%H:%i:%s') as login_time_str,
            FROM_UNIXTIME(u.session, '%H:%i:%s') as session_exp_str,
            u.lab_session,
            ur.user_role_name,
            ls.lab_session_path
        FROM users u
        LEFT JOIN user_roles ur ON ur.user_role_id = u.role
        LEFT JOIN lab_sessions ls ON ls.lab_session_id = u.lab_session
        WHERE u.session IS NOT NULL
          AND u.session > UNIX_TIMESTAMP()
          AND u.cookie IS NOT NULL
          AND u.cookie != ''
          {role_filter_active}
        ORDER BY u.online_time DESC;
    """)
    for au in active_users:
        p = au.get("lab_session_path")
        au["lab_filename"] = os.path.basename(p) if p and p != "NULL" else ""

    return jsonify({
        "success": True,
        "sessions": sessions,
        "active_users": active_users
    })

@app.route("/api/lab-sessions/stop", methods=["POST"])
def api_lab_sessions_stop():
    data = request.json or {}
    session_ids = data.get("session_ids", [])
    if not session_ids:
        return jsonify({"success": False, "message": "Pilih minimal 1 sesi untuk dihentikan"}), 400

    results = []
    stopped_count = 0
    for sid in session_ids:
        res = exec_session_action("stop", sid)
        if res.get("result"):
            stopped_count += 1
            run_execute(f"UPDATE lab_sessions SET lab_session_running = 0 WHERE lab_session_id = '{sid}';")
            run_execute(f"UPDATE node_sessions SET node_session_running = 0 WHERE node_session_lab = '{sid}';")
        results.append({"session_id": sid, "status": res})

    return jsonify({
        "success": True,
        "stopped_count": stopped_count,
        "results": results
    })

@app.route("/api/lab-sessions/destroy", methods=["POST"])
def api_lab_sessions_destroy():
    data = request.json or {}
    session_ids = data.get("session_ids", [])
    if not session_ids:
        return jsonify({"success": False, "message": "Pilih minimal 1 sesi untuk ditutup"}), 400

    results = []
    destroyed_count = 0
    for sid in session_ids:
        res = exec_session_action("destroy", sid)
        if res.get("result"):
            destroyed_count += 1
            run_execute(f"DELETE FROM node_sessions WHERE node_session_lab = '{sid}';")
            run_execute(f"DELETE FROM lab_sessions WHERE lab_session_id = '{sid}';")
            run_execute(f"UPDATE users SET lab_session = null WHERE lab_session = '{sid}';")
        results.append({"session_id": sid, "status": res})

    return jsonify({
        "success": True,
        "destroyed_count": destroyed_count,
        "results": results
    })

# ----------------- HTML TEMPLATES -----------------

HTML_LOGIN = """
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <title>PNETLab Control Plane // Autentikasi</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">
    <link href="/static/bootstrap.min.css?v=20261105_02" rel="stylesheet">
    <style>
        :root {
            --bg-base: #0a0f1c;
            --bg-surface: rgba(17, 24, 39, 0.72);
            --border-color: rgba(148, 163, 184, 0.14);
            --accent: #8ab4ff;
            --accent-2: #a78bfa;
            --text-main: #e8edf7;
            --text-muted: #8a96ad;
        }
        * { -webkit-font-smoothing: antialiased; }
        body {
            background-color: var(--bg-base);
            background-image:
                radial-gradient(900px 600px at 12% 8%, rgba(99, 102, 241, 0.20), transparent 60%),
                radial-gradient(800px 600px at 90% 95%, rgba(20, 184, 166, 0.14), transparent 60%),
                radial-gradient(600px 400px at 85% 10%, rgba(167, 139, 250, 0.10), transparent 60%);
            background-attachment: fixed;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: "Inter", "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, system-ui, sans-serif;
            color: var(--text-main);
            padding: 24px;
        }
        .login-card {
            max-width: 420px;
            width: 100%;
            background: var(--bg-surface);
            backdrop-filter: blur(18px) saturate(140%);
            -webkit-backdrop-filter: blur(18px) saturate(140%);
            border: 1px solid var(--border-color);
            border-radius: 20px;
            box-shadow: 0 30px 80px -20px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.04);
            position: relative;
            overflow: hidden;
            animation: fadeUp 0.5s ease both;
        }
        @keyframes fadeUp {
            from { opacity: 0; transform: translateY(12px); }
            to { opacity: 1; transform: translateY(0); }
        }
        .login-card::before {
            content: '';
            position: absolute;
            top: 0; left: 24px; right: 24px;
            height: 1px;
            background: linear-gradient(90deg, transparent, rgba(138, 180, 255, 0.8), rgba(167, 139, 250, 0.8), transparent);
        }
        .terminal-header {
            display: flex;
            align-items: center;
            gap: 7px;
            padding: 14px 20px;
            background: rgba(255, 255, 255, 0.02);
            border-bottom: 1px solid var(--border-color);
        }
        .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; opacity: 0.85; }
        .dot-red { background: #f87171; }
        .dot-yellow { background: #fbbf24; }
        .dot-green { background: #34d399; }
        .prompt-text {
            margin-left: 8px;
            font-size: 0.74rem;
            color: var(--text-muted);
            font-family: "JetBrains Mono", Consolas, monospace;
            letter-spacing: 0.3px;
        }
        .form-control-dark {
            background: rgba(2, 6, 23, 0.55);
            border: 1px solid rgba(148, 163, 184, 0.18);
            color: var(--text-main);
            border-radius: 12px;
            padding: 12px 16px;
            transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
        }
        .form-control-dark::placeholder { color: #5b6780; }
        .form-control-dark:focus {
            background: rgba(2, 6, 23, 0.75);
            border-color: rgba(138, 180, 255, 0.65);
            box-shadow: 0 0 0 4px rgba(138, 180, 255, 0.14);
            color: #fff;
        }
        .btn-devops {
            background: linear-gradient(135deg, #6366f1 0%, #3b82f6 100%);
            border: none;
            color: #fff;
            font-weight: 600;
            letter-spacing: 0.3px;
            border-radius: 12px;
            padding: 12px;
            box-shadow: 0 10px 24px -10px rgba(99, 102, 241, 0.7);
            transition: transform 0.15s ease, box-shadow 0.2s ease, filter 0.2s ease;
        }
        .btn-devops:hover {
            transform: translateY(-1px);
            filter: brightness(1.08);
            box-shadow: 0 14px 30px -10px rgba(99, 102, 241, 0.85);
            color: #fff;
        }
        .btn-devops:active { transform: translateY(0); }
        .text-muted { color: var(--text-muted) !important; }
    </style>
</head>
<body>
    <div class="login-card">
        <div class="terminal-header">
            <span class="dot dot-red"></span>
            <span class="dot dot-yellow"></span>
            <span class="dot dot-green"></span>
            <span class="prompt-text">gateway-autentikasi // {{ request.host }}</span>
        </div>
        <div class="p-4">
            <div class="text-center mb-4">
                <div class="d-inline-flex align-items-center justify-content-center p-3 rounded-circle mb-3" style="background: rgba(14, 165, 233, 0.1); border: 1px solid rgba(14, 165, 233, 0.25);">
                    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect>
                        <rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect>
                        <line x1="6" y1="6" x2="6.01" y2="6"></line>
                        <line x1="6" y1="18" x2="6.01" y2="18"></line>
                    </svg>
                </div>
                <h5 class="fw-bold text-white mb-1 tracking-wide">PNETLab Control Plane</h5>
                <p class="small text-muted mb-0">Konsol Manajemen Infrastruktur & Alokasi Pod Siswa</p>
            </div>

            {% if msg %}
            <div class="alert py-2 small mb-3 text-center" style="background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.3); color: #fca5a5;">
                {{ msg }}
            </div>
            {% endif %}

            <form method="POST">
                <div class="mb-3">
                    <label class="form-label small fw-semibold text-secondary" style="letter-spacing: 0.5px;">KATA SANDI ADMINISTRATOR</label>
                    <input type="password" name="password" class="form-control form-control-dark" placeholder="Masukkan kata sandi admin PNETLab..." autofocus required>
                </div>
                <button type="submit" class="btn btn-devops w-100 mt-2">
                    MASUK KE PANEL KONTROL
                </button>
            </form>

            <div class="mt-4 pt-3 border-top border-secondary border-opacity-25 text-center">
                <span class="badge" style="background: rgba(16, 185, 129, 0.12); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.25); font-size: 0.7rem; letter-spacing: 0.5px;">
                    ● NODE-01: ONLINE (PORT 14725)
                </span>
            </div>
        </div>
    </div>

    
    </div>

</body>
</html>
"""

HTML_DASHBOARD = """
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <title>PNETLab Control Plane // Konsol DevOps & Orchestrator</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">
    <link href="/static/bootstrap.min.css?v=20261105_02" rel="stylesheet">
    <style>
        :root {
            --bg-base: #0a0f1c;
            --bg-surface: rgba(17, 24, 39, 0.70);
            --bg-surface-solid: #111827;
            --bg-surface-alt: rgba(255, 255, 255, 0.025);
            --bg-terminal: rgba(2, 6, 23, 0.60);
            --border-color: rgba(148, 163, 184, 0.13);
            --border-highlight: rgba(148, 163, 184, 0.26);
            --cyan-primary: #8ab4ff;
            --cyan-glow: rgba(138, 180, 255, 0.14);
            --indigo: #818cf8;
            --emerald: #34d399;
            --amber: #fbbf24;
            --rose: #fb7185;
            --violet: #a78bfa;
            --text-main: #e8edf7;
            --text-muted: #9aa6bd;
            --text-dim: #6b7790;
            --radius-lg: 18px;
            --radius-md: 12px;
            --shadow-soft: 0 20px 50px -24px rgba(0, 0, 0, 0.70);
        }

        * { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }

        body {
            background-color: var(--bg-base);
            background-image:
                radial-gradient(1100px 700px at 0% 0%, rgba(99, 102, 241, 0.16), transparent 60%),
                radial-gradient(900px 700px at 100% 100%, rgba(20, 184, 166, 0.10), transparent 60%),
                radial-gradient(700px 500px at 100% 0%, rgba(167, 139, 250, 0.08), transparent 60%);
            background-attachment: fixed;
            color: var(--text-main);
            font-family: "Inter", "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, system-ui, sans-serif;
            font-size: 0.92rem;
            letter-spacing: 0.1px;
            min-height: 100vh;
        }

        .mono {
            font-family: "JetBrains Mono", "Cascadia Code", Consolas, "Liberation Mono", Menlo, monospace !important;
            letter-spacing: 0.2px;
        }

        a { color: var(--cyan-primary); }
        .text-muted { color: var(--text-muted) !important; }
        .text-dim { color: var(--text-dim) !important; }
        .text-rose { color: var(--rose) !important; }
        .text-info { color: #7dd3fc !important; }
        .text-warning { color: var(--amber) !important; }
        .text-success { color: var(--emerald) !important; }
        .text-danger { color: var(--rose) !important; }
        .text-secondary { color: var(--text-dim) !important; }
        hr { border-color: var(--border-color); opacity: 1; }

        /* ===== Top Navbar (glass, sticky) ===== */
        .devops-navbar {
            position: sticky;
            top: 0;
            z-index: 1030;
            background: rgba(10, 15, 28, 0.72);
            backdrop-filter: blur(16px) saturate(140%);
            -webkit-backdrop-filter: blur(16px) saturate(140%);
            border-bottom: 1px solid var(--border-color);
            padding: 14px 28px;
        }
        .brand-title {
            font-size: 1.02rem;
            font-weight: 700;
            letter-spacing: 0.2px;
            color: #fff;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .brand-title svg {
            padding: 6px;
            width: 34px;
            height: 34px;
            border-radius: 10px;
            background: linear-gradient(135deg, rgba(99, 102, 241, 0.25), rgba(59, 130, 246, 0.15));
            border: 1px solid rgba(138, 180, 255, 0.25);
            stroke: #a5b4fc;
        }
        .live-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: var(--emerald);
            box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.6);
            animation: pulse-green 2.4s infinite;
            display: inline-block;
        }
        @keyframes pulse-green {
            0% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.55); }
            70% { box-shadow: 0 0 0 7px rgba(52, 211, 153, 0); }
            100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }
        }

        .status-pill {
            background: rgba(52, 211, 153, 0.08);
            border: 1px solid rgba(52, 211, 153, 0.22);
            color: #6ee7b7;
            font-size: 0.7rem;
            padding: 4px 11px;
            border-radius: 999px;
            font-weight: 600;
            letter-spacing: 0.4px;
            display: inline-flex;
            align-items: center;
            gap: 7px;
        }

        .telemetry-badge {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            color: var(--text-muted);
            font-size: 0.74rem;
            padding: 6px 12px;
            border-radius: 999px;
        }

        /* ===== Sidebar & App Shell Layout ===== */
        .app-shell {
            display: flex;
            min-height: calc(100vh - 65px);
            align-items: stretch;
        }
        .devops-sidebar {
            width: 265px;
            flex-shrink: 0;
            background: rgba(10, 15, 28, 0.78);
            backdrop-filter: blur(16px) saturate(140%);
            -webkit-backdrop-filter: blur(16px) saturate(140%);
            border-right: 1px solid var(--border-color);
            padding: 18px 14px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            position: sticky;
            top: 63px;
            height: calc(100vh - 63px);
            overflow-y: auto;
            transition: width 0.25s cubic-bezier(0.4, 0, 0.2, 1), padding 0.25s ease, opacity 0.2s ease, border-color 0.25s ease;
            z-index: 1020;
        }
        .app-shell.sidebar-hidden .devops-sidebar {
            width: 0 !important;
            padding-left: 0 !important;
            padding-right: 0 !important;
            border-right-color: transparent !important;
            opacity: 0;
            overflow: hidden;
            pointer-events: none;
        }
        .sidebar-section-label {
            font-size: 0.66rem;
            font-weight: 700;
            letter-spacing: 1.2px;
            text-transform: uppercase;
            color: var(--text-dim);
            padding: 4px 12px 10px;
        }
        .devops-nav-pills {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .devops-nav-pills .nav-link {
            border: 1px solid transparent;
            border-radius: 12px;
            font-weight: 600;
            color: var(--text-muted);
            padding: 11px 14px;
            font-size: 0.82rem;
            letter-spacing: 0.2px;
            background: transparent;
            cursor: pointer;
            text-align: left;
            display: flex;
            align-items: center;
            gap: 10px;
            white-space: nowrap;
            transition: color 0.2s ease, background 0.2s ease, box-shadow 0.2s ease, transform 0.15s ease;
        }
        .devops-nav-pills .nav-link:hover {
            color: #fff;
            background: rgba(255, 255, 255, 0.045);
            transform: translateX(2px);
        }
        .devops-nav-pills .nav-link.active {
            background: linear-gradient(135deg, rgba(99, 102, 241, 0.28), rgba(59, 130, 246, 0.18));
            border-color: rgba(138, 180, 255, 0.28);
            color: #fff !important;
            box-shadow: 0 8px 22px -10px rgba(99, 102, 241, 0.75), inset 0 1px 0 rgba(255, 255, 255, 0.06);
        }
        .sidebar-footer {
            margin-top: 20px;
            padding: 12px;
            border-radius: 12px;
            background: rgba(255, 255, 255, 0.025);
            border: 1px solid var(--border-color);
            font-size: 0.72rem;
            color: var(--text-dim);
        }
        .app-main {
            flex: 1;
            min-width: 0;
        }
        .btn-sidebar-toggle {
            width: 36px;
            height: 36px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            border-radius: 10px;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--border-color);
            color: var(--text-main);
            cursor: pointer;
            transition: all 0.2s ease;
        }
        .btn-sidebar-toggle:hover {
            border-color: rgba(138, 180, 255, 0.45);
            background: rgba(138, 180, 255, 0.1);
            color: #fff;
        }
        @media (max-width: 991.98px) {
            .devops-sidebar {
                position: fixed;
                left: 0;
                top: 63px;
                height: calc(100vh - 63px);
                box-shadow: 20px 0 60px rgba(0, 0, 0, 0.75);
            }
        }

        /* ===== Cards & Surfaces (glass) ===== */
        .devops-card {
            background: var(--bg-surface);
            backdrop-filter: blur(14px) saturate(130%);
            -webkit-backdrop-filter: blur(14px) saturate(130%);
            border: 1px solid var(--border-color);
            border-radius: var(--radius-lg);
            box-shadow: var(--shadow-soft), inset 0 1px 0 rgba(255, 255, 255, 0.03);
            margin-bottom: 24px;
            overflow: hidden;
            animation: fadeUp 0.35s ease both;
        }
        @keyframes fadeUp {
            from { opacity: 0; transform: translateY(8px); }
            to { opacity: 1; transform: translateY(0); }
        }
        .devops-card-header {
            padding: 18px 22px;
            border-bottom: 1px solid var(--border-color);
            background: var(--bg-surface-alt);
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            flex-wrap: wrap;
        }
        .devops-card-header .fs-6 { font-size: 0.92rem !important; letter-spacing: 0.4px; }
        .devops-card-body {
            padding: 22px;
        }

        /* ===== Metric Cards ===== */
        .metric-card {
            background: var(--bg-surface);
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 20px 20px 18px;
            position: relative;
            overflow: hidden;
            box-shadow: var(--shadow-soft);
            transition: transform 0.25s ease, border-color 0.25s ease, box-shadow 0.25s ease;
        }
        .metric-card:hover {
            transform: translateY(-3px);
            border-color: var(--border-highlight);
            box-shadow: 0 26px 50px -24px rgba(0, 0, 0, 0.85);
        }
        .metric-card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 20px;
            right: 20px;
            height: 2px;
            border-radius: 0 0 4px 4px;
            opacity: 0.9;
        }
        .metric-card::after {
            content: '';
            position: absolute;
            width: 140px;
            height: 140px;
            right: -50px;
            top: -60px;
            border-radius: 50%;
            opacity: 0.12;
            filter: blur(10px);
            pointer-events: none;
        }
        .metric-blue::before { background: linear-gradient(90deg, #60a5fa, #818cf8); }
        .metric-blue::after { background: #60a5fa; }
        .metric-green::before { background: linear-gradient(90deg, #34d399, #2dd4bf); }
        .metric-green::after { background: #34d399; }
        .metric-amber::before { background: linear-gradient(90deg, #fbbf24, #f97316); }
        .metric-amber::after { background: #fbbf24; }
        .metric-purple::before { background: linear-gradient(90deg, #a78bfa, #f472b6); }
        .metric-purple::after { background: #a78bfa; }

        .metric-label {
            font-size: 0.7rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-dim);
            margin-bottom: 8px;
        }
        .metric-value {
            font-size: 1.85rem;
            font-weight: 700;
            color: #fff;
            margin-bottom: 4px;
            letter-spacing: -0.5px;
            font-family: "Inter", "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
            font-variant-numeric: tabular-nums;
        }
        .metric-sub {
            font-size: 0.78rem;
            color: var(--text-muted);
        }

        /* ===== Progress bars ===== */
        .devops-progress {
            height: 6px;
            background: rgba(148, 163, 184, 0.12);
            border-radius: 999px;
            overflow: hidden;
            margin-top: 10px;
        }
        .devops-progress-bar {
            height: 100%;
            border-radius: 999px;
            transition: width 0.6s cubic-bezier(0.22, 1, 0.36, 1);
        }
        .bg-cyan-glow { background: linear-gradient(90deg, #60a5fa, #818cf8); }
        .bg-green-glow { background: linear-gradient(90deg, #34d399, #2dd4bf); }

        /* ===== Tables ===== */
        .table-responsive { border-radius: 0 0 var(--radius-lg) var(--radius-lg); }
        .devops-table {
            color: var(--text-main);
            margin-bottom: 0;
            vertical-align: middle;
            --bs-table-bg: transparent;
        }
        .devops-table thead th {
            background: rgba(2, 6, 23, 0.45) !important;
            color: var(--text-dim) !important;
            border-bottom: 1px solid var(--border-color) !important;
            border-top: none !important;
            font-size: 0.68rem;
            text-transform: uppercase;
            letter-spacing: 0.9px;
            font-weight: 600;
            padding: 13px 16px;
            white-space: nowrap;
        }
        .devops-table tbody td {
            background: transparent !important;
            border-bottom: 1px solid rgba(148, 163, 184, 0.07) !important;
            color: var(--text-main) !important;
            padding: 13px 16px;
            font-size: 0.85rem;
            transition: background 0.15s ease;
        }
        .devops-table tbody tr:last-child td { border-bottom: none !important; }
        .devops-table tbody tr:hover td {
            background: rgba(138, 180, 255, 0.045) !important;
        }

        /* ===== Badges & Tags ===== */
        .badge {
            font-weight: 600;
            letter-spacing: 0.3px;
            border-radius: 999px;
            padding: 0.42em 0.8em;
        }
        .badge.bg-secondary {
            background: rgba(148, 163, 184, 0.12) !important;
            color: var(--text-muted) !important;
            border: 1px solid rgba(148, 163, 184, 0.18);
        }
        .badge-pod {
            background: rgba(129, 140, 248, 0.12);
            border: 1px solid rgba(129, 140, 248, 0.28);
            color: #c7d2fe;
            font-family: "JetBrains Mono", Consolas, monospace;
            font-weight: 600;
            font-size: 0.72rem;
            padding: 4px 10px;
            border-radius: 999px;
            letter-spacing: 0.3px;
            white-space: nowrap;
        }
        .code-tag, code {
            background: rgba(2, 6, 23, 0.55);
            border: 1px solid var(--border-color);
            color: #a5c8ff;
            font-family: "JetBrains Mono", Consolas, monospace;
            padding: 2px 8px;
            border-radius: 7px;
            font-size: 0.78rem;
        }

        /* ===== Forms & Inputs ===== */
        .form-label-devops {
            font-size: 0.72rem;
            font-weight: 600;
            color: var(--text-muted);
            letter-spacing: 0.7px;
            text-transform: uppercase;
            margin-bottom: 8px;
        }
        .form-control-devops, .form-select-devops {
            background-color: rgba(2, 6, 23, 0.55) !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            color: var(--text-main) !important;
            border-radius: var(--radius-md) !important;
            padding: 10px 14px;
            font-size: 0.88rem;
            transition: border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.2s ease;
        }
        .form-control-devops::placeholder { color: #5b6780 !important; }
        .form-control-devops:focus, .form-select-devops:focus {
            background-color: rgba(2, 6, 23, 0.75) !important;
            border-color: rgba(138, 180, 255, 0.6) !important;
            box-shadow: 0 0 0 4px rgba(138, 180, 255, 0.13) !important;
            color: #fff !important;
        }
        .form-select-devops option { background: #111827; color: var(--text-main); }
        .form-check-input {
            background-color: rgba(2, 6, 23, 0.6) !important;
            border-color: rgba(148, 163, 184, 0.3) !important;
            cursor: pointer;
        }
        .form-check-input:checked {
            background-color: #6366f1 !important;
            border-color: #6366f1 !important;
        }
        .form-check-input:focus { box-shadow: 0 0 0 4px rgba(99, 102, 241, 0.2) !important; }
        .form-switch .form-check-input:checked { background-color: #6366f1 !important; }

        /* ===== Buttons ===== */
        .btn { border-radius: var(--radius-md); font-weight: 600; letter-spacing: 0.2px; }
        .btn-cyan, .btn-primary {
            background: linear-gradient(135deg, #6366f1 0%, #3b82f6 100%) !important;
            border: none !important;
            color: #fff !important;
            font-weight: 600;
            border-radius: var(--radius-md);
            box-shadow: 0 10px 24px -12px rgba(99, 102, 241, 0.8);
            transition: transform 0.15s ease, box-shadow 0.2s ease, filter 0.2s ease;
        }
        .btn-cyan:hover, .btn-primary:hover {
            transform: translateY(-1px);
            filter: brightness(1.08);
            box-shadow: 0 14px 28px -12px rgba(99, 102, 241, 0.95);
            color: #fff !important;
        }
        .btn-amber {
            background: linear-gradient(135deg, #f59e0b 0%, #f97316 100%);
            border: none;
            color: #1a1206;
            font-weight: 700;
            border-radius: var(--radius-md);
            box-shadow: 0 10px 24px -12px rgba(245, 158, 11, 0.8);
            transition: transform 0.15s ease, box-shadow 0.2s ease, filter 0.2s ease;
        }
        .btn-amber:hover {
            transform: translateY(-1px);
            filter: brightness(1.06);
            box-shadow: 0 14px 28px -12px rgba(245, 158, 11, 0.95);
            color: #1a1206;
        }
        .btn-rose {
            background: linear-gradient(135deg, #f43f5e 0%, #e11d48 100%);
            border: none;
            color: #fff;
            font-weight: 600;
            border-radius: var(--radius-md);
            box-shadow: 0 10px 24px -12px rgba(244, 63, 94, 0.8);
            transition: transform 0.15s ease, box-shadow 0.2s ease, filter 0.2s ease;
        }
        .btn-rose:hover {
            transform: translateY(-1px);
            filter: brightness(1.06);
            box-shadow: 0 14px 28px -12px rgba(244, 63, 94, 0.95);
            color: #fff;
        }
        .btn-amber:disabled, .btn-rose:disabled, .btn-cyan:disabled {
            opacity: 0.4;
            box-shadow: none;
            transform: none;
            filter: grayscale(0.3);
        }
        .btn-dark-outline {
            background: rgba(255, 255, 255, 0.025);
            border: 1px solid rgba(148, 163, 184, 0.2);
            color: var(--text-muted);
            border-radius: var(--radius-md);
            font-size: 0.8rem;
            transition: all 0.2s ease;
        }
        .btn-dark-outline:hover {
            border-color: rgba(138, 180, 255, 0.45);
            color: #fff;
            background: rgba(138, 180, 255, 0.07);
        }
        .btn-outline-danger {
            border-color: rgba(251, 113, 133, 0.4);
            color: var(--rose);
            border-radius: 999px !important;
        }
        .btn-outline-danger:hover {
            background: rgba(251, 113, 133, 0.12);
            border-color: var(--rose);
            color: #fff;
        }

        /* ===== Terminal Window Widget ===== */
        .terminal-box {
            background: var(--bg-terminal);
            border: 1px solid var(--border-color);
            border-radius: 14px;
            overflow: hidden;
            font-family: "JetBrains Mono", Consolas, monospace;
        }
        .terminal-topbar {
            background: rgba(255, 255, 255, 0.025);
            padding: 10px 14px;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            align-items: center;
            gap: 7px;
        }
        .terminal-content {
            padding: 14px;
            max-height: 280px;
            overflow-y: auto;
            font-size: 0.78rem;
            line-height: 1.6;
        }

        /* ===== Bootstrap Modal / Alerts ===== */
        .modal-backdrop.show { opacity: 0.6; backdrop-filter: blur(4px); }
        .modal-content {
            background: rgba(17, 24, 39, 0.92) !important;
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
            border: 1px solid var(--border-color) !important;
            border-radius: var(--radius-lg) !important;
            box-shadow: 0 40px 90px -30px rgba(0, 0, 0, 0.9) !important;
            color: var(--text-main);
        }
        .modal-header, .modal-footer { border-color: var(--border-color) !important; }
        .alert { border-radius: var(--radius-md); border-width: 1px; }
        .spinner-border { color: var(--cyan-primary); }

        /* ===== Layout spacing ===== */
        .container-fluid.px-4 { max-width: 1600px; margin-left: auto; margin-right: auto; }

        /* ===== Custom Scrollbar ===== */
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.18); border-radius: 999px; border: 2px solid transparent; background-clip: padding-box; }
        ::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.32); background-clip: padding-box; }
        ::selection { background: rgba(129, 140, 248, 0.35); color: #fff; }
    </style>
</head>
<body>

    <!-- TOP TELEMETRY NAVBAR -->
    <nav class="devops-navbar d-flex flex-wrap align-items-center justify-content-between">
        <div class="d-flex align-items-center gap-3">
            <button class="btn-sidebar-toggle" id="btn-toggle-sidebar" onclick="toggleSidebar()" title="Tampilkan / Sembunyikan Menu Sidebar">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <line x1="3" y1="6" x2="21" y2="6"></line>
                    <line x1="3" y1="12" x2="21" y2="12"></line>
                    <line x1="3" y1="18" x2="21" y2="18"></line>
                </svg>
            </button>
            <span class="brand-title">
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <polygon points="12 2 2 7 12 12 22 7 12 2"></polygon>
                    <polyline points="2 17 12 22 22 17"></polyline>
                    <polyline points="2 12 12 17 22 12"></polyline>
                </svg>
                PNETLAB CORE <span class="text-secondary fw-normal">v5.3.11</span>
            </span>
            <div class="status-pill ms-2">
                <span class="live-dot"></span>
                <span>SISTEM BERJALAN NORMAL</span>
            </div>
        </div>

        <div class="d-flex align-items-center gap-3 mt-2 mt-md-0">
            <div class="telemetry-badge mono">
                IP CLUSTER: <span class="text-white fw-bold">{{ request.host }}</span>
            </div>
            <button class="btn btn-dark-outline btn-sm py-1 px-2 mono" onclick="loadOverview();" title="Segarkan Data Telemetri">
                ⟳ SEGARKAN
            </button>

            <div class="d-flex align-items-center gap-2 border-start border-secondary ps-3 ms-1">
                <span class="badge bg-secondary text-light mono" style="font-size: 0.7rem;">PERAN: ROOT_ADMIN</span>
                <a href="/logout" class="btn btn-outline-danger btn-sm py-1 px-2" style="font-size: 0.75rem;">KELUAR</a>
            </div>
        </div>
    </nav>

    <div class="app-shell" id="app-shell">

        <!-- LEFT COLLAPSIBLE SIDEBAR -->
        <aside class="devops-sidebar" id="app-sidebar">
            <div>
                <div class="sidebar-section-label mono">Navigasi Panel</div>
                <div class="devops-nav-pills mono" id="mainTab">
                    <button class="nav-link active" id="overview-tab" onclick="switchTab('overview')">
                        <span>📊</span><span>[01] Telemetri Sistem</span>
                    </button>
                    <button class="nav-link" id="bulkuser-tab" onclick="switchTab('bulkuser')">
                        <span>⚡</span><span>[02] Pembuatan Akun</span>
                    </button>
                    <button class="nav-link" id="labperms-tab" onclick="switchTab('labperms')">
                        <span>🛠️</span><span>[03] Kontrol Akses Lab</span>
                    </button>
                    <button class="nav-link" id="users-tab" onclick="switchTab('users')">
                        <span>👥</span><span>[04] Daftar Siswa</span>
                    </button>
                    <button class="nav-link" id="labsessions-tab" onclick="switchTab('labsessions')">
                        <span>🛑</span><span>[05] Sesi Lab Aktif</span>
                    </button>
                </div>
            </div>

            <div class="sidebar-footer mono">
                <div class="text-muted mb-1" style="font-size: 0.68rem;">WAKTU SERVER AKTIF</div>
                <div class="text-light fw-bold" id="live-time">-</div>
                <div class="mt-2 pt-2" style="border-top: 1px solid var(--border-color); font-size: 0.68rem;">
                    Tip: Klik ikon <span class="text-info">☰</span> di atas untuk sembunyikan menu.
                </div>
            </div>
        </aside>

        <!-- MAIN WORKSPACE -->
        <main class="app-main">
        <div class="container-fluid px-4 py-4">

        <!-- ================= TAB 1: TELEMETRI OVERVIEW ================= -->
        <div class="tab-pane show active" id="overview">
            
            <!-- METRICS ROW -->
            <div class="row g-3 mb-4">
                <div class="col-xl-3 col-md-6">
                    <div class="metric-card metric-blue">
                        <div class="metric-label">Alokasi Memori (RAM)</div>
                        <div class="metric-value" id="stat-ram">-- / -- GB</div>
                        <div class="d-flex justify-content-between metric-sub">
                            <span id="stat-ram-detail">Tersedia: -- GB</span>
                            <span class="mono" id="stat-ram-pct">--%</span>
                        </div>
                        <div class="devops-progress">
                            <div class="devops-progress-bar bg-cyan-glow" id="bar-ram" style="width: 0%"></div>
                        </div>
                    </div>
                </div>

                <div class="col-xl-3 col-md-6">
                    <div class="metric-card metric-green">
                        <div class="metric-label">Kapasitas Penyimpanan (Disk)</div>
                        <div class="metric-value" id="stat-disk">-- GB</div>
                        <div class="d-flex justify-content-between metric-sub">
                            <span id="stat-disk-detail">Sisa Bebas: -- GB</span>
                            <span class="mono" id="stat-disk-pct">--%</span>
                        </div>
                        <div class="devops-progress">
                            <div class="devops-progress-bar bg-green-glow" id="bar-disk" style="width: 0%"></div>
                        </div>
                    </div>
                </div>

                <div class="col-xl-3 col-md-6">
                    <div class="metric-card metric-purple">
                        <div class="metric-label">Pod Siswa Terdaftar</div>
                        <div class="metric-value" id="stat-students">--</div>
                        <div class="d-flex justify-content-between metric-sub">
                            <span id="stat-users-detail">Total Akun: --</span>
                            <span class="badge bg-primary" style="font-size: 0.65rem;">AKTIF</span>
                        </div>
                        <div class="devops-progress">
                            <div class="devops-progress-bar" style="background: var(--violet); width: 100%"></div>
                        </div>
                    </div>
                </div>

                <div class="col-xl-3 col-md-6">
                    <div class="metric-card metric-amber">
                        <div class="metric-label">Topologi Lab Cluster (.UNL)</div>
                        <div class="metric-value" id="stat-labs">--</div>
                        <div class="d-flex justify-content-between metric-sub">
                            <span id="stat-uptime">Waktu Aktif: --</span>
                            <span class="mono text-warning">SIAP PAKAI</span>
                        </div>
                        <div class="devops-progress">
                            <div class="devops-progress-bar" style="background: var(--amber); width: 100%"></div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- LOWER GRID: ROLES & LIVE RUNNING NODES -->
            <div class="row g-4">
                <div class="col-lg-6">
                    <div class="devops-card h-100">
                        <div class="devops-card-header">
                            <div class="d-flex align-items-center gap-2">
                                <span class="mono fw-bold text-light">DIREKTORI ROLE & WORKSPACE LAB</span>
                            </div>
                            <span class="badge bg-secondary mono">PNETLAB_DB</span>
                        </div>
                        <div class="p-0">
                            <div class="table-responsive">
                                <table class="table devops-table">
                                    <thead>
                                        <tr>
                                            <th>ID ROLE</th>
                                            <th>NAMA KELAS</th>
                                            <th>WORKSPACE TERKAIT</th>
                                        </tr>
                                    </thead>
                                    <tbody id="roles-table-body">
                                        <tr><td colspan="3" class="text-center py-4 text-muted">Memuat daftar role...</td></tr>
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col-lg-6">
                    <div class="devops-card h-100">
                        <div class="devops-card-header">
                            <div class="d-flex align-items-center gap-2">
                                <span class="mono fw-bold text-light">PROSES INSTANCE AKTIF (HYPERVISOR)</span>
                            </div>
                            <span class="status-pill mono" style="font-size: 0.68rem;" id="running-procs-badge">
                                0 NODE AKTIF
                            </span>
                        </div>
                        <div class="devops-card-body p-3">
                            <div class="terminal-box">
                                <div class="terminal-topbar">
                                    <span class="dot dot-red"></span>
                                    <span class="dot dot-yellow"></span>
                                    <span class="dot dot-green"></span>
                                    <span class="prompt-text">monitor virtualisasi qemu-system / iol / dynamips</span>
                                </div>
                                <div class="terminal-content" id="running-nodes-list">
                                    <span class="text-muted">Memindai proses virtualisasi yang aktif...</span>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- SISWA SUDAH LOGIN HARI INI (HARI AKTIF) -->
            <div class="devops-card mt-4">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light">SISWA YANG SUDAH LOGIN DI HARI AKTIF</span>
                        <div class="small text-muted">Daftar siswa yang tercatat login ke PNETLab pada tanggal aktif hari ini.</div>
                    </div>
                    <div class="d-flex align-items-center gap-2 flex-wrap">
                        <input type="text" id="today-login-search" class="form-control form-control-devops form-control-sm mono" placeholder="Cari NISN / Nama / Kelas..." style="width: 210px;" onkeyup="filterTodayLogins()">
                        <span class="badge bg-secondary mono" id="today-active-date">TANGGAL: -</span>
                        <span class="status-pill mono" id="today-login-count-badge">0 SISWA LOGIN</span>
                    </div>
                </div>
                <div class="p-0">
                    <div class="table-responsive">
                        <table class="table devops-table">
                            <thead>
                                <tr>
                                    <th>POD</th>
                                    <th>NISN / USERNAME</th>
                                    <th>NAMA SISWA</th>
                                    <th>KELAS / ROLE</th>
                                    <th>IP KOMPUTER</th>
                                    <th>JAM LOGIN</th>
                                    <th>STATUS SESI</th>
                                    <th>LAB TERBUKA</th>
                                </tr>
                            </thead>
                            <tbody id="today-logins-body">
                                <tr><td colspan="8" class="text-center py-4 text-muted mono">Memuat data login siswa hari ini...</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

        </div>

        <!-- ================= TAB 2: BATCH PROVISIONING ================= -->
        <div class="tab-pane" id="bulkuser" style="display: none;">
            <div class="devops-card">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light fs-6">ENGINE ALOKASI AKUN & POD SISWA MASSAL</span>
                        <div class="small text-muted">Membuat akun siswa offline, enkripsi sandi (SHA256), alokasi nomor Pod urut, dan direktori workspace lab secara otomatis.</div>
                    </div>
                    <span class="badge" style="background: rgba(14, 165, 233, 0.2); color: var(--cyan-primary); border: 1px solid rgba(14, 165, 233, 0.4);">
                        AUTOPROVISION v2
                    </span>
                </div>
                <div class="devops-card-body">
                    <div class="row g-4">
                        <div class="col-lg-5">

                            <!-- CSV Import Box -->
                            <div class="mb-3 p-3 rounded" style="background: rgba(99, 102, 241, 0.08); border: 1px solid rgba(138, 180, 255, 0.28);">
                                <div class="d-flex justify-content-between align-items-center mb-2">
                                    <label class="form-label-devops mb-0 text-info">📥 IMPORT DATA SISWA (CSV)</label>
                                    <a href="/api/users/template-csv" class="btn btn-dark-outline btn-sm py-1 px-2 mono" style="font-size: 0.72rem;">
                                        ⬇ DOWNLOAD TEMPLATE CSV
                                    </a>
                                </div>
                                <div class="text-dim small mono mb-2" style="font-size: 0.72rem;">
                                    Format kolom: <code class="code-tag">nisn,nama,jenis_kelamin,kelas</code> (otomatis membuat role kelas jika belum ada).
                                </div>
                                <input type="file" id="csv-user-file" class="form-control form-control-devops form-control-sm mono" accept=".csv,text/csv" onchange="handleCsvFileUpload(this)">
                            </div>

                            <!-- Role Selection -->
                            <div class="mb-3">
                                <label class="form-label-devops">1. Target Kelas (Role)</label>
                                <select id="bulk-role-select" class="form-select form-select-devops mono"></select>
                                <div class="p-2 mt-2 rounded mono small" style="background: #090e17; border: 1px solid var(--border-color);" id="bulk-workspace-hint">
                                    WORKSPACE TARGET: -
                                </div>
                            </div>

                            <!-- Password Mode -->
                            <div class="mb-3">
                                <label class="form-label-devops">2. Kebijakan Keamanan Kata Sandi</label>
                                <select id="bulk-pwd-mode" class="form-select form-select-devops mono" onchange="togglePasswordInput()">
                                    <option value="nisn" selected>Sesuai NISN (Kata Sandi = NISN Siswa)</option>
                                    <option value="uniform">Sandi Seragam (Satu Kata Sandi Untuk Seluruh Kelas)</option>
                                </select>
                            </div>

                            <div class="mb-3" id="uniform-pwd-container" style="display:none;">
                                <label class="form-label-devops">Kata Sandi Seragam Kelas</label>
                                <input type="text" id="bulk-uniform-pwd" class="form-control form-control-devops mono" placeholder="Contoh: Siswa@123">
                            </div>

                            <!-- Input Area -->
                            <div class="mb-3">
                                <label class="form-label-devops">3. Daftar Nomor Induk / NISN Siswa</label>
                                <textarea id="bulk-nisn-input" class="form-control form-control-devops mono" rows="8" placeholder="Tempelkan daftar NISN siswa di sini (dipisahkan baris baru, koma, atau spasi)...&#10;0103689055&#10;0105099562&#10;0098513659"></textarea>
                                <div class="form-text text-dim small">Sistem otomatis mendeteksi baris baru, spasi, atau tanda koma. Duplikat ditangani dengan aman.</div>
                            </div>

                            <button class="btn btn-cyan w-100 py-2 mono fw-bold" onclick="submitBulkUsers()">
                                ⚡ JALANKAN PEMBUATAN AKUN SEKARANG
                            </button>
                        </div>

                        <!-- Results Window -->
                        <div class="col-lg-7">
                            <label class="form-label-devops">TELEMETRI HASIL PEMBUATAN AKUN</label>
                            <div id="bulk-result-container">
                                <div class="p-5 text-center rounded border" style="background: #090e17; border-color: var(--border-color) !important;">
                                    <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="mb-2">
                                        <rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect>
                                        <rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect>
                                    </svg>
                                    <p class="text-muted mb-0 small mono">Menunggu eksekusi pembuatan akun. Pod yang berhasil dibuat akan ditampilkan di panel ini.</p>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- ================= TAB 3: LAB PERMISSIONS & TOPOLOGY ================= -->
        <div class="tab-pane" id="labperms" style="display: none;">

            <!-- DIRECT CLASS CLONE BOX -->
            <div class="devops-card" style="border-top: 3px solid var(--amber) !important;">
                <div class="devops-card-header" style="background: rgba(245, 158, 11, 0.05);">
                    <div class="d-flex align-items-center gap-2">
                        <span class="badge" style="background: rgba(245, 158, 11, 0.2); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4);">
                            BATCH DEPLOYER
                        </span>
                        <span class="mono fw-bold text-white fs-6">ORCHESTRATOR TOPOLOGI SATU KELAS (OTOMATIS)</span>
                    </div>
                    <span class="badge mono" id="batch-workspace-badge" style="background: #090e17; border: 1px solid var(--border-color); color: var(--cyan-primary);">
                        WORKSPACE: /Lab Siswa/11 TKJ 2
                    </span>
                </div>
                <div class="devops-card-body">
                    <p class="text-muted small mb-3">
                        Menyalin topologi template master ke seluruh siswa di kelas. Otomatis menyetel atribut XML hak akses (Who can Open, Join, Edit) ke nomor Pod siswa masing-masing:
                        <code class="code-tag">openable="2"</code>, <code class="code-tag">joinable="2"</code>, <code class="code-tag">editable="2"</code>.
                    </p>

                    <div class="row g-3 align-items-end">
                        <div class="col-md-4">
                            <label class="form-label-devops">1. Target Kelas (Role)</label>
                            <select id="batch-role-select" class="form-select form-select-devops mono" onchange="onBatchRoleSelectChange()"></select>
                            <div class="text-dim small mt-1 mono" id="batch-student-count-hint">Memuat data siswa...</div>
                        </div>
                        <div class="col-md-5">
                            <label class="form-label-devops">2. Template Master Sumber (.unl)</label>
                            <select id="batch-template-select" class="form-select form-select-devops mono"></select>
                            <div class="text-dim small mt-1">Perangkat router, mikrotik, switch, dan kabel koneksi dari template ini akan diduplikasi.</div>
                        </div>
                        <div class="col-md-3">
                            <button class="btn btn-amber w-100 py-2 mono fw-bold" id="btn-batch-clone" onclick="executeBatchCloneDirect()">
                                ⚡ BUAT LAB UNTUK SEMUA SISWA
                            </button>
                        </div>
                    </div>

                    <div id="batch-clone-result-box" class="mt-3" style="display: none;"></div>
                </div>
            </div>

            <!-- LABS ROSTER & ACL AUDIT -->
            <div class="devops-card">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light fs-6">MATRIKS KONTROL HAK AKSES WORKSPACE LAB</span>
                        <div class="small text-muted">Audit dan sinkronisasi hak akses (Who can Open, Join, Edit) setiap lab siswa.</div>
                    </div>
                    <div class="d-flex align-items-center gap-2">
                        <label class="form-label-devops mb-0 me-1">KELAS:</label>
                        <select id="perm-role-select" class="form-select form-select-devops form-select-sm mono" style="width: 190px;" onchange="loadRoleLabs()"></select>
                        <button class="btn btn-dark-outline btn-sm mono" onclick="loadRoleLabs()">⟳</button>
                    </div>
                </div>
                <div class="p-0">
                    <div class="table-responsive">
                        <table class="table devops-table">
                            <thead>
                                <tr>
                                    <th>FILE TOPOLOGI (.UNL)</th>
                                    <th>PEMILIK (POD SISWA)</th>
                                    <th>WHO CAN OPEN</th>
                                    <th>WHO CAN JOIN</th>
                                    <th>WHO CAN EDIT</th>
                                    <th class="text-end">AKSI</th>
                                </tr>
                            </thead>
                            <tbody id="lab-perms-body">
                                <tr><td colspan="6" class="text-center py-4 text-muted mono">Memuat repository topologi...</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

            <!-- INDIVIDUAL STUDENT LAB PROVISIONER -->
            <div class="devops-card" style="border: 1px dashed var(--border-highlight);">
                <div class="devops-card-header" style="background: rgba(255, 255, 255, 0.02);">
                    <span class="mono fw-bold text-light small">DUPLIKASI LAB KHUSUS SATU SISWA</span>
                    <span class="badge bg-secondary mono">PROVISI INDIVIDUAL</span>
                </div>
                <div class="devops-card-body">
                    <div class="row g-3">
                        <div class="col-md-4">
                            <label class="form-label-devops">Template Sumber</label>
                            <select id="clone-template-select" class="form-select form-select-devops form-select-sm mono"></select>
                        </div>
                        <div class="col-md-4">
                            <label class="form-label-devops">Siswa Target (Pod)</label>
                            <select id="clone-student-select" class="form-select form-select-devops form-select-sm mono" onchange="onSelectStudentToClone()"></select>
                        </div>
                        <div class="col-md-4">
                            <label class="form-label-devops">Nama File Lab (.unl)</label>
                            <input type="text" id="clone-student-name" class="form-control form-control-devops form-control-sm mono" placeholder="Contoh: AHMAD_FERDI_MAULANA">
                        </div>
                    </div>
                    <div class="text-end mt-3 pt-2 border-top border-secondary border-opacity-25">
                        <button class="btn btn-cyan btn-sm px-4 mono fw-bold" onclick="cloneLabForStudent()">
                            BUAT LAB SISWA TERPILIH
                        </button>
                    </div>
                </div>
            </div>

        </div>

        <!-- ================= TAB 4: ROSTER & PURGE ================= -->
        <div class="tab-pane" id="users" style="display: none;">
            <div class="devops-card">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light fs-6">DAFTAR SISWA & MANAJEMEN PENGGUNA</span>
                        <div class="small text-muted">Periksa alokasi pod siswa dan hapus akun secara aman jika sudah tidak digunakan.</div>
                    </div>
                    <div class="d-flex align-items-center gap-2">
                        <select id="filter-user-role" class="form-select form-select-devops form-select-sm mono" onchange="loadUsersList()" style="width: 180px;">
                            <option value="">SEMUA ROLE</option>
                        </select>
                        <button class="btn btn-dark-outline btn-sm mono" onclick="loadUsersList()">⟳</button>
                    </div>
                </div>
                <div class="devops-card-body pb-0">
                    
                    <!-- Search & Action Bar -->
                    <div class="d-flex flex-wrap justify-content-between align-items-center p-3 rounded mb-3" style="background: #090e17; border: 1px solid var(--border-color);">
                        <div class="d-flex align-items-center gap-3 mb-2 mb-md-0">
                            <div class="form-check">
                                <input class="form-check-input" type="checkbox" id="check-all-users" onchange="toggleSelectAllUsers(this)" style="background-color: #0f172a; border-color: #334155;">
                                <label class="form-check-label mono small text-muted" for="check-all-users">PILIH SEMUA</label>
                            </div>
                            <span id="selected-users-count" class="badge mono" style="background: rgba(14, 165, 233, 0.2); color: var(--cyan-primary); border: 1px solid rgba(14, 165, 233, 0.4);">
                                0 DIPILIH
                            </span>
                            <div class="form-check form-switch small ms-2">
                                <input class="form-check-input" type="checkbox" id="delete-associated-labs" style="background-color: #0f172a; border-color: #334155;">
                                <label class="form-check-label text-rose mono small fw-semibold" for="delete-associated-labs">
                                    [BAHAYA] Hapus juga file lab (.unl) terkait dari server
                                </label>
                            </div>
                        </div>

                        <div class="d-flex align-items-center gap-2">
                            <input type="text" id="roster-search" class="form-control form-control-devops form-control-sm mono" placeholder="Cari NISN atau Nama..." style="width: 200px;" onkeyup="filterRosterTable()">

                            <button class="btn btn-dark-outline btn-sm mono" onclick="openPasteDeleteBox()">
                                📋 HAPUS VIA DAFTAR NISN
                            </button>
                            <button class="btn btn-rose btn-sm mono" id="btn-delete-selected" onclick="deleteSelectedUsers()" disabled>
                                🗑️ HAPUS SISWA TERPILIH
                            </button>
                        </div>
                    </div>

                    <!-- Inline Box for Paste Deletion -->
                    <div id="paste-delete-box" class="p-3 mb-3 rounded" style="display: none; background: rgba(225, 29, 72, 0.08); border: 1px solid rgba(225, 29, 72, 0.3);">
                        <div class="d-flex justify-content-between align-items-center mb-2">
                            <span class="mono fw-bold text-rose small">TEMPEL DAFTAR NISN SISWA UNTUK DIHAPUS:</span>
                            <button class="btn btn-sm btn-dark-outline py-0" onclick="closePasteDeleteBox()">BATAL</button>
                        </div>
                        <textarea id="paste-delete-nisn" class="form-control form-control-devops mono mb-2" rows="4" placeholder="Tempelkan daftar NISN di sini (dipisahkan baris baru, spasi, atau koma)..."></textarea>
                        <div class="d-flex justify-content-end gap-2">
                            <button class="btn btn-dark-outline btn-sm mono" onclick="closePasteDeleteBox()">BATAL</button>
                            <button class="btn btn-rose btn-sm mono" onclick="submitPasteDelete()">EKSEKUSI HAPUS</button>
                        </div>
                    </div>

                </div>

                <div class="p-0">
                    <div class="table-responsive">
                        <table class="table devops-table" id="roster-table">
                            <thead>
                                <tr>
                                    <th style="width: 40px;" class="text-center">#</th>
                                    <th>POD</th>
                                    <th>NISN / USERNAME</th>
                                    <th>NAMA SISWA</th>
                                    <th>ROLE</th>
                                    <th>WORKSPACE AKTIF</th>
                                    <th>STATUS</th>
                                    <th style="width: 70px;" class="text-center">AKSI</th>
                                </tr>
                            </thead>
                            <tbody id="users-table-body">
                                <tr><td colspan="8" class="text-center py-4 text-muted mono">Memuat data pengguna...</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
        </div>

    </div>

    
        <!-- ================= TAB 5: SESI LAB AKTIF (RUNNING LAB SESSIONS) ================= -->
        <div class="tab-pane" id="labsessions" style="display: none;">
            <!-- USER YANG SEDANG AKTIF (LOGIN SEKARANG) -->
            <div class="devops-card mb-4">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light fs-6">USER YANG SEDANG AKTIF (LOGIN SEKARANG)</span>
                        <div class="small text-muted">Pengguna dengan sesi login web PNETLab yang masih aktif (belum logout &amp; belum kedaluwarsa).</div>
                    </div>
                    <div class="d-flex align-items-center gap-2">
                        <span class="status-pill mono" id="active-logged-users-badge">0 USER ONLINE</span>
                        <button class="btn btn-dark-outline btn-sm mono" onclick="loadLabSessions()">⟳</button>
                    </div>
                </div>
                <div class="p-0">
                    <div class="table-responsive">
                        <table class="table devops-table">
                            <thead>
                                <tr>
                                    <th>POD</th>
                                    <th>USERNAME / NISN</th>
                                    <th>NAMA LENGKAP</th>
                                    <th>KELAS / ROLE</th>
                                    <th>IP ADDRESS</th>
                                    <th>WAKTU LOGIN</th>
                                    <th>SESI BERAKHIR</th>
                                    <th>LAB TERBUKA</th>
                                </tr>
                            </thead>
                            <tbody id="active-logged-users-body">
                                <tr><td colspan="8" class="text-center py-3 text-muted mono">Memuat user yang sedang login...</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

            <div class="devops-card">
                <div class="devops-card-header">
                    <div>
                        <span class="mono fw-bold text-light fs-6">MONITORING SESI LAB & KONTROL NODE SISWA</span>
                        <div class="small text-muted">Pantau lab siswa yang sedang aktif. Anda dapat menghentikan node (Stop) atau menutup sesi (Destroy) secara individual per siswa tanpa mengganggu siswa lain yang sedang tampil/presentasi.</div>
                    </div>
                    <div class="d-flex align-items-center gap-2">
                        <select id="filter-session-role" class="form-select form-select-devops form-select-sm mono" onchange="loadLabSessions()" style="width: 180px;">
                            <option value="">SEMUA ROLE</option>
                        </select>
                        <button class="btn btn-dark-outline btn-sm mono" onclick="loadLabSessions()">⟳</button>
                    </div>
                </div>
                <div class="devops-card-body pb-0">
                    <div class="d-flex flex-wrap justify-content-between align-items-center p-3 rounded mb-3" style="background: #090e17; border: 1px solid var(--border-color);">
                        <div class="d-flex align-items-center gap-3 mb-2 mb-md-0">
                            <div class="form-check">
                                <input class="form-check-input" type="checkbox" id="check-all-sessions" onchange="toggleSelectAllSessions(this)" style="background-color: #0f172a; border-color: #334155;">
                                <label class="form-check-label mono small text-muted" for="check-all-sessions">PILIH SEMUA</label>
                            </div>
                            <span id="selected-sessions-count" class="badge mono" style="background: rgba(14, 165, 233, 0.2); color: var(--cyan-primary); border: 1px solid rgba(14, 165, 233, 0.4);">
                                0 SESI DIPILIH
                            </span>
                            <span class="text-dim small mono ms-2">
                                💡 Pilih hanya sesi yang ingin dihentikan agar sesi siswa yang sedang presentasi tetap menyala normal.
                            </span>
                        </div>
                        <div class="d-flex align-items-center gap-2">
                            <button class="btn btn-amber btn-sm mono" id="btn-stop-selected" onclick="stopSelectedSessions()" disabled>
                                🛑 STOP NODE TERPILIH
                            </button>
                            <button class="btn btn-rose btn-sm mono" id="btn-destroy-selected" onclick="destroySelectedSessions()" disabled>
                                ⚡ TUTUP SESI TERPILIH
                            </button>
                        </div>
                    </div>
                </div>
                <div class="p-0">
                    <div class="table-responsive">
                        <table class="table devops-table" id="sessions-table">
                            <thead>
                                <tr>
                                    <th style="width: 40px;" class="text-center">#</th>
                                    <th>ID SESI</th>
                                    <th>POD SISWA</th>
                                    <th>NISN / USERNAME</th>
                                    <th>NAMA SISWA</th>
                                    <th>STATUS LOGIN</th>
                                    <th>FILE LAB (.UNL)</th>
                                    <th>NODE AKTIF</th>
                                    <th>STATUS LAB</th>
                                    <th style="width: 190px;" class="text-center">AKSI INDIVIDUAL</th>
                                </tr>
                            </thead>
                            <tbody id="lab-sessions-body">
                                <tr><td colspan="10" class="text-center py-4 text-muted mono">Memuat data sesi lab aktif...</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
        </div>

        </div>
        </main>
    </div>

    <script src="/static/bootstrap.bundle.min.js?v=20261105_02"></script>
    <script>
        let currentRoles = [];
        let currentStudents = [];
        let currentTemplates = [];
        let allUsersData = [];
        let todayLoginsData = [];

        function toggleSidebar() {
            const shell = document.getElementById('app-shell');
            if (!shell) return;
            shell.classList.toggle('sidebar-hidden');
            try {
                localStorage.setItem('pnet_sidebar_hidden', shell.classList.contains('sidebar-hidden') ? '1' : '0');
            } catch (e) {}
        }

        (function initSidebarState() {
            try {
                if (localStorage.getItem('pnet_sidebar_hidden') === '1') {
                    const shell = document.getElementById('app-shell');
                    if (shell) shell.classList.add('sidebar-hidden');
                }
            } catch (e) {}
        })();

        // Live Clock
        function updateClock() {
            const now = new Date();
            const el = document.getElementById('live-time');
            if (el) el.innerText = now.toTimeString().split(' ')[0] + ' WIB';
        }
        setInterval(updateClock, 1000);
        updateClock();

        // Tab Switching
        function switchTab(tabId) {
            const tabs = ['overview', 'bulkuser', 'labperms', 'users', 'labsessions'];
            tabs.forEach(t => {
                const el = document.getElementById(t);
                const btn = document.getElementById(t + '-tab');
                if (el) {
                    if (t === tabId) {
                        el.style.display = 'block';
                        el.classList.add('show', 'active');
                    } else {
                        el.style.display = 'none';
                        el.classList.remove('show', 'active');
                    }
                }
                if (btn) {
                    if (t === tabId) {
                        btn.classList.add('active');
                    } else {
                        btn.classList.remove('active');
                    }
                }
            });

            if (tabId === 'labperms') {
                loadRoleLabs();
                onBatchRoleSelectChange();
            } else if (tabId === 'users') {
                loadUsersList();
            } else if (tabId === 'labsessions') {
                loadLabSessions();
            }

            if (window.innerWidth < 992) {
                const shell = document.getElementById('app-shell');
                if (shell) shell.classList.add('sidebar-hidden');
            }
        }

        async function init() {
            await loadOverview();
            await loadRolesDropdown();
            await loadTemplatesDropdown();
            await loadRoleLabs();
            await loadUsersList();
            await loadLabSessions();
            
            onBatchRoleSelectChange();
        }

        async function loadOverview() {
            try {
                const res = await fetch('/api/overview');
                const data = await res.json();
                if (data.success) {
                    const st = data.stats;
                    
                    // RAM
                    document.getElementById('stat-ram').innerText = `${st.memory.used_gb} / ${st.memory.total_gb} GB`;
                    document.getElementById('stat-ram-detail').innerText = `Tersedia: ${st.memory.available_gb} GB`;
                    const ramPct = Math.round((st.memory.used_gb / (st.memory.total_gb || 1)) * 100);
                    document.getElementById('stat-ram-pct').innerText = `${ramPct}%`;
                    document.getElementById('bar-ram').style.width = `${ramPct}%`;

                    // Disk
                    document.getElementById('stat-disk').innerText = `${st.disk.used_gb} GB`;
                    document.getElementById('stat-disk-detail').innerText = `Sisa bebas: ${st.disk.free_gb} GB`;
                    document.getElementById('stat-disk-pct').innerText = `${st.disk.percent}`;
                    document.getElementById('bar-disk').style.width = st.disk.percent;

                    // Students
                    document.getElementById('stat-students').innerText = data.counts.students || 0;
                    document.getElementById('stat-users-detail').innerText = `Total: ${data.counts.total_users} (Admin: ${data.counts.admins})`;

                    // Labs & Uptime
                    document.getElementById('stat-labs').innerText = data.counts.total_labs;
                    document.getElementById('stat-uptime').innerText = `Aktif: ${st.uptime}`;

                    // Roles table
                    let rhtml = '';
                    currentRoles = data.roles;
                    data.roles.forEach(r => {
                        rhtml += `<tr><td><span class="badge bg-secondary mono">${r.user_role_id}</span></td><td><strong class="text-light">${r.user_role_name}</strong></td><td><code class="code-tag">${r.user_role_workspace}</code></td></tr>`;
                    });
                    document.getElementById('roles-table-body').innerHTML = rhtml;

                    // Running nodes
                    let nhtml = '';
                    const badge = document.getElementById('running-procs-badge');
                    if (st.running_nodes.length === 0) {
                        nhtml = '<div class="text-muted text-center py-4 mono">● Tidak ada node/mesin virtual yang aktif saat ini</div>';
                        if (badge) badge.innerText = '0 NODE AKTIF';
                    } else {
                        if (badge) badge.innerText = `${st.running_nodes.length} NODE AKTIF`;
                        st.running_nodes.forEach(p => {
                            nhtml += `
                            <div class="d-flex justify-content-between align-items-center py-1 border-bottom border-secondary border-opacity-25">
                                <div>
                                    <span class="text-info">PID ${p.pid}</span>
                                    <span class="text-light ms-2">${p.cmd}</span>
                                </div>
                                <div>
                                    <span class="badge bg-danger mono py-1">CPU: ${p.cpu}%</span>
                                    <span class="badge bg-primary mono py-1 ms-1">RAM: ${p.mem}%</span>
                                </div>
                            </div>
                            `;
                        });
                    }
                    document.getElementById('running-nodes-list').innerHTML = nhtml;

                    // Today logins
                    todayLoginsData = data.today_logins || [];
                    const dateEl = document.getElementById('today-active-date');
                    if (dateEl) dateEl.innerText = `TANGGAL: ${data.active_date || '-'}`;
                    const cntBadge = document.getElementById('today-login-count-badge');
                    if (cntBadge) cntBadge.innerText = `${todayLoginsData.length} SISWA LOGIN`;
                    renderTodayLogins(todayLoginsData);
                }
            } catch (err) {
                console.error("loadOverview err:", err);
            }
        }

        function filterTodayLogins() {
            const q = (document.getElementById('today-login-search')?.value || '').toLowerCase().trim();
            if (!q) {
                renderTodayLogins(todayLoginsData);
                return;
            }
            const filtered = todayLoginsData.filter(u =>
                (u.username || '').toLowerCase().includes(q) ||
                (u.name || '').toLowerCase().includes(q) ||
                (u.user_role_name || '').toLowerCase().includes(q) ||
                (u.ip || '').toLowerCase().includes(q)
            );
            renderTodayLogins(filtered);
        }

        function renderTodayLogins(list) {
            const tbody = document.getElementById('today-logins-body');
            if (!tbody) return;
            if (!list || list.length === 0) {
                tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-muted mono">Belum ada siswa yang login pada hari aktif ini.</td></tr>';
                return;
            }
            let html = '';
            list.forEach(u => {
                const uName = (u.name && u.name !== 'NULL') ? u.name : '-';
                const roleName = (u.user_role_name && u.user_role_name !== 'NULL') ? u.user_role_name : `Role ${u.role}`;
                const ipAddr = (u.ip && u.ip !== 'NULL') ? u.ip : '-';
                const isOnline = String(u.is_online) === '1';
                const statusBadge = isOnline
                    ? '<span class="status-pill mono">● SEDANG AKTIF</span>'
                    : '<span class="badge bg-secondary mono">○ SUDAH LOGIN</span>';
                const labCell = u.lab_filename
                    ? `<code class="code-tag">${u.lab_filename}</code>`
                    : '<span class="text-dim mono small">-</span>';

                html += `
                <tr>
                    <td><span class="badge-pod">Pod ${u.pod}</span></td>
                    <td><strong class="text-light mono">${u.username}</strong></td>
                    <td class="text-light">${uName}</td>
                    <td><span class="badge bg-secondary mono">${roleName}</span></td>
                    <td><span class="mono text-info small">${ipAddr}</span></td>
                    <td><span class="mono text-light">${u.login_time_str || '-'}</span></td>
                    <td>${statusBadge}</td>
                    <td>${labCell}</td>
                </tr>`;
            });
            tbody.innerHTML = html;
        }

        async function loadTemplatesDropdown() {
            try {
                const res = await fetch('/api/templates');
                const data = await res.json();
                if (data.success) {
                    currentTemplates = data.templates;
                    let opts = '';
                    data.templates.forEach(t => {
                        opts += `<option value="${t.path}">${t.name} (${t.path})</option>`;
                    });
                    document.getElementById('clone-template-select').innerHTML = opts;
                    document.getElementById('batch-template-select').innerHTML = opts;
                }
            } catch (err) { console.error(err); }
        }

        async function loadRolesDropdown() {
            try {
                const res = await fetch('/api/roles');
                const data = await res.json();
                if (data.success) {
                    currentRoles = data.roles;
                    let opts = '';
                    data.roles.forEach(r => {
                        opts += `<option value="${r.user_role_id}" data-ws="${r.user_role_workspace}">${r.user_role_name} (${r.user_role_workspace})</option>`;
                    });
                    document.getElementById('bulk-role-select').innerHTML = opts;
                    document.getElementById('perm-role-select').innerHTML = opts;
                    document.getElementById('filter-user-role').innerHTML = '<option value="">SEMUA ROLE</option>' + opts;
                    document.getElementById('filter-session-role').innerHTML = '<option value="">SEMUA ROLE</option>' + opts;
                    document.getElementById('batch-role-select').innerHTML = opts;
                    
                    const tkj = data.roles.find(r => r.user_role_name.includes("11 TKJ 2"));
                    if (tkj) {
                        document.getElementById('bulk-role-select').value = tkj.user_role_id;
                        document.getElementById('perm-role-select').value = tkj.user_role_id;
                        document.getElementById('batch-role-select').value = tkj.user_role_id;
                    }
                    updateBulkWorkspaceHint();
                }
            } catch (err) { console.error(err); }
        }

        function updateBulkWorkspaceHint() {
            const sel = document.getElementById('bulk-role-select');
            const opt = sel.options[sel.selectedIndex];
            if (opt) {
                document.getElementById('bulk-workspace-hint').innerHTML = `WORKSPACE TARGET: <span class="text-info fw-bold">${opt.getAttribute('data-ws')}</span>`;
            }
        }
        document.getElementById('bulk-role-select').addEventListener('change', updateBulkWorkspaceHint);

        async function onBatchRoleSelectChange() {
            const roleId = document.getElementById('batch-role-select').value || '2';
            try {
                const res = await fetch(`/api/role-summary?role_id=${roleId}`);
                const data = await res.json();
                if (data.success) {
                    document.getElementById('batch-workspace-badge').innerHTML = `WORKSPACE TARGET: <strong>${data.workspace}</strong>`;
                    document.getElementById('batch-student-count-hint').innerText = `Terdaftar ${data.student_count} siswa (${data.existing_labs_count} file lab terdeteksi di folder ini)`;
                }
            } catch (e) { console.error(e); }
        }

        async function executeBatchCloneDirect() {
            const roleId = document.getElementById('batch-role-select').value;
            const templatePath = document.getElementById('batch-template-select').value;
            const btn = document.getElementById('btn-batch-clone');
            const resultBox = document.getElementById('batch-clone-result-box');

            if (!roleId || !templatePath) {
                alert("Harap pilih Role Kelas dan Template terlebih dahulu.");
                return;
            }

            const role = currentRoles.find(r => r.user_role_id == roleId);
            const roleName = role ? role.user_role_name : `Role ${roleId}`;

            if (!confirm(`Buat file lab .unl otomatis dari template "${templatePath}" untuk SEMUA siswa di kelas "${roleName}" yang belum punya lab?`)) {
                return;
            }

            btn.disabled = true;
            btn.innerHTML = '⏳ SEDANG MEMBUAT FILE LAB...';
            resultBox.style.display = 'block';
            resultBox.innerHTML = '<div class="p-3 text-center rounded border border-warning" style="background:#090e17;"><div class="spinner-border spinner-border-sm text-warning me-2"></div>Menyalin topologi master dan menyetel izin Pod siswa...</div>';

            try {
                const res = await fetch('/api/labs/clone-batch-for-class', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        role_id: roleId,
                        template_path: templatePath
                    })
                });
                const result = await res.json();
                btn.disabled = false;
                btn.innerHTML = '⚡ BUAT LAB UNTUK SEMUA SISWA';

                if (result.success) {
                    let html = `
                    <div class="alert py-2 mb-2 mono" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #34d399;">
                        <strong>✓ BERHASIL:</strong> Dibuat <strong>${result.created_count} file lab baru</strong> di folder <code>${result.workspace}</code> (${result.skipped_count} dilewati karena sudah ada).
                    </div>
                    `;
                    if (result.created && result.created.length > 0) {
                        html += `
                        <div class="table-responsive rounded border border-secondary border-opacity-25" style="max-height: 250px; overflow-y: auto;">
                            <table class="table devops-table table-sm mb-0">
                                <thead><tr><th>NAMA SISWA</th><th>POD</th><th>FILE (.UNL)</th><th>HAK AKSES</th></tr></thead>
                                <tbody>
                        `;
                        result.created.forEach(c => {
                            html += `
                            <tr>
                                <td><strong class="text-light">${c.name}</strong></td>
                                <td><span class="badge-pod">Pod ${c.pod}</span></td>
                                <td><code class="code-tag">${c.file}</code></td>
                                <td><span class="badge bg-success mono">Admin & Pod ${c.pod}</span></td>
                            </tr>
                            `;
                        });
                        html += `</tbody></table></div>`;
                    }
                    resultBox.innerHTML = html;

                    loadRoleLabs();
                    loadOverview();
                    onBatchRoleSelectChange();
                } else {
                    resultBox.innerHTML = `<div class="alert alert-danger mono">${result.message}</div>`;
                }
            } catch (err) {
                btn.disabled = false;
                btn.innerHTML = '⚡ BUAT LAB UNTUK SEMUA SISWA';
                resultBox.innerHTML = `<div class="alert alert-danger mono">Error: ${err.message}</div>`;
            }
        }

        let parsedCsvUsers = [];

        function togglePasswordInput() {
            const mode = document.getElementById('bulk-pwd-mode').value;
            document.getElementById('uniform-pwd-container').style.display = (mode === 'uniform') ? 'block' : 'none';
        }

        async function handleCsvFileUpload(input) {
            const file = input.files && input.files[0];
            if (!file) return;

            const container = document.getElementById('bulk-result-container');
            container.innerHTML = '<div class="text-center py-4 mono text-info"><div class="spinner-border spinner-border-sm me-2"></div>Membaca & memvalidasi file CSV...</div>';

            try {
                const csvText = await file.text();
                const res = await fetch('/api/users/parse-csv', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({csv_text: csvText})
                });
                const data = await res.json();
                if (!data.success) {
                    container.innerHTML = `<div class="alert alert-danger mono">${data.message}</div>`;
                    input.value = '';
                    return;
                }

                parsedCsvUsers = data.students || [];
                renderCsvPreview(parsedCsvUsers, file.name);

                if (confirm(`Ditemukan ${parsedCsvUsers.length} data siswa dari file "${file.name}".\n\nApakah Anda ingin langsung membuatkan akun user PNETLab sekalian sekarang?`)) {
                    await submitCsvUsers();
                }
            } catch (err) {
                container.innerHTML = `<div class="alert alert-danger mono">Error membaca CSV: ${err.message}</div>`;
            } finally {
                input.value = '';
            }
        }

        function renderCsvPreview(students, filename) {
            const container = document.getElementById('bulk-result-container');
            let html = `
            <div class="alert py-2 mb-3 mono d-flex flex-wrap justify-content-between align-items-center gap-2" style="background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35); color: #7dd3fc;">
                <span><strong>PREVIEW CSV (${filename || 'file.csv'}):</strong> ${students.length} siswa siap dibuatkan akun.</span>
                <button class="btn btn-cyan btn-sm mono" onclick="submitCsvUsers()">⚡ BUAT AKUN DARI CSV INI</button>
            </div>
            <div class="table-responsive rounded border border-secondary border-opacity-25" style="max-height: 320px; overflow-y: auto;">
                <table class="table devops-table table-sm">
                    <thead><tr><th>#</th><th>NISN</th><th>NAMA SISWA</th><th>JK</th><th>KELAS</th></tr></thead>
                    <tbody>
            `;
            students.forEach((s, idx) => {
                html += `<tr>
                    <td class="mono text-dim">${idx + 1}</td>
                    <td><strong class="text-light mono">${s.nisn}</strong></td>
                    <td class="text-light">${s.name}</td>
                    <td><span class="badge bg-secondary mono">${s.jenis_kelamin || '-'}</span></td>
                    <td><code class="code-tag">${s.kelas || '(Ikut Role Terpilih)'}</code></td>
                </tr>`;
            });
            html += `</tbody></table></div>`;
            container.innerHTML = html;
        }

        async function submitCsvUsers() {
            if (!parsedCsvUsers || parsedCsvUsers.length === 0) {
                alert("Belum ada data CSV yang dimuat.");
                return;
            }
            const roleId = document.getElementById('bulk-role-select').value;
            const pwdMode = document.getElementById('bulk-pwd-mode').value;
            const uniformPwd = document.getElementById('bulk-uniform-pwd').value;
            if (pwdMode === 'uniform' && !uniformPwd) {
                alert("Masukkan Kata Sandi Seragam terlebih dahulu.");
                return;
            }

            const container = document.getElementById('bulk-result-container');
            container.innerHTML = '<div class="text-center py-4 mono text-info"><div class="spinner-border spinner-border-sm me-2"></div>Membuat akun siswa dari CSV & menyinkronkan role kelas...</div>';

            try {
                const res = await fetch('/api/users/bulk', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        role_id: roleId,
                        password_mode: pwdMode,
                        default_password: uniformPwd,
                        auto_create_role: true,
                        users: parsedCsvUsers
                    })
                });
                const result = await res.json();
                renderBulkResult(result);
            } catch (err) {
                container.innerHTML = `<div class="alert alert-danger mono">Error: ${err.message}</div>`;
            }
        }

        function renderBulkResult(result) {
            const container = document.getElementById('bulk-result-container');
            if (!result.success) {
                container.innerHTML = `<div class="alert alert-danger mono">${result.message}</div>`;
                return;
            }
            let html = `
            <div class="alert py-2 mb-3 mono" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #34d399;">
                <strong>PROVISIONING SELESAI:</strong> ${result.created_count} akun dibuat. (${result.skipped_count} dilewati/sudah ada).
            </div>
            <div class="table-responsive rounded border border-secondary border-opacity-25" style="max-height: 320px; overflow-y: auto;">
                <table class="table devops-table table-sm">
                    <thead><tr><th>NISN / USERNAME</th><th>NAMA</th><th>KELAS</th><th>POD</th><th>KATA SANDI AWAL</th></tr></thead>
                    <tbody>
            `;
            result.created.forEach(c => {
                html += `<tr>
                    <td><strong class="text-light mono">${c.username}</strong></td>
                    <td class="text-light">${c.name || '-'}</td>
                    <td><span class="badge bg-secondary mono">${c.kelas || '-'}</span></td>
                    <td><span class="badge-pod">Pod ${c.pod}</span></td>
                    <td><code class="code-tag">${c.password}</code></td>
                </tr>`;
            });
            if (result.created.length === 0) {
                html += `<tr><td colspan="5" class="text-center text-muted mono py-3">Semua NISN yang dimasukkan sudah terdaftar sebelumnya.</td></tr>`;
            }
            html += `</tbody></table></div>`;
            container.innerHTML = html;

            loadOverview();
            loadRolesDropdown();
            loadUsersList();
        }

        async function submitBulkUsers() {
            const roleId = document.getElementById('bulk-role-select').value;
            const pwdMode = document.getElementById('bulk-pwd-mode').value;
            const uniformPwd = document.getElementById('bulk-uniform-pwd').value;
            const rawInput = document.getElementById('bulk-nisn-input').value.trim();

            if (!rawInput) {
                alert("Harap masukkan daftar NISN siswa terlebih dahulu.");
                return;
            }

            const cleanText = rawInput.replace(/,/g, ' ').replace(/;/g, ' ');
            const nisnList = cleanText.split(/\\s+/).filter(x => x.length > 0);

            if (nisnList.length === 0) {
                alert("Daftar NISN tidak valid.");
                return;
            }

            const postData = {
                role_id: roleId,
                password_mode: pwdMode,
                default_password: uniformPwd,
                users: nisnList
            };

            const container = document.getElementById('bulk-result-container');
            container.innerHTML = '<div class="text-center py-4 mono text-cyan"><div class="spinner-border spinner-border-sm text-info mb-2" role="status"></div><p class="text-muted small">Memproses pembuatan akun ke database PNETLab...</p></div>';

            try {
                const res = await fetch('/api/users/bulk', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(postData)
                });
                const result = await res.json();
                if (result.success) {
                    let html = `
                    <div class="alert py-2 mb-3 mono" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #34d399;">
                        <strong>PROVISIONING SELESAI:</strong> ${result.created_count} akun dibuat. (${result.skipped_count} dilewati/sudah ada).
                    </div>
                    <div class="table-responsive rounded border border-secondary border-opacity-25" style="max-height: 320px; overflow-y: auto;">
                        <table class="table devops-table table-sm">
                            <thead><tr><th>NISN / USERNAME</th><th>POD</th><th>KATA SANDI AWAL</th></tr></thead>
                            <tbody>
                    `;
                    result.created.forEach(c => {
                        html += `<tr><td><strong class="text-light mono">${c.username}</strong></td><td><span class="badge-pod">Pod ${c.pod}</span></td><td><code class="code-tag">${c.password}</code></td></tr>`;
                    });
                    if (result.created.length === 0) {
                        html += `<tr><td colspan="3" class="text-center text-muted mono py-3">Semua NISN yang dimasukkan sudah terdaftar sebelumnya.</td></tr>`;
                    }
                    html += `</tbody></table></div>`;
                    container.innerHTML = html;

                    loadOverview();
                    loadUsersList();
                    loadRoleLabs();
                    onBatchRoleSelectChange();
                } else {
                    container.innerHTML = `<div class="alert alert-danger mono">${result.message}</div>`;
                }
            } catch (err) {
                container.innerHTML = `<div class="alert alert-danger mono">Error: ${err.message}</div>`;
            }
        }

        async function loadRoleLabs() {
            const roleId = document.getElementById('perm-role-select').value || '2';
            const tbody = document.getElementById('lab-perms-body');
            tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-muted mono"><div class="spinner-border spinner-border-sm me-2"></div>Memindai direktori lab...</td></tr>';

            try {
                const res = await fetch(`/api/labs/by-role?role_id=${roleId}`);
                const data = await res.json();
                if (data.success) {
                    currentStudents = data.students;

                    let s_opts = '<option value="">-- Pilih Siswa Target --</option>';
                    data.students.forEach(s => {
                        const displayName = (s.name && s.name !== 'NULL') ? s.name : s.username;
                        s_opts += `<option value="${s.pod}" data-name="${displayName}">${displayName} (NISN: ${s.username} - Pod ${s.pod})</option>`;
                    });
                    document.getElementById('clone-student-select').innerHTML = s_opts;

                    if (data.labs.length === 0) {
                        tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-muted mono">Tidak ada file .unl di workspace ini.</td></tr>';
                        return;
                    }

                    let rows = '';
                    data.labs.forEach(lab => {
                        const openBadge = lab.openable === '2' ? `<span class="badge bg-success mono">Pod ${lab.openable_emails || '-'}</span>` : (lab.openable === '1' ? '<span class="badge bg-warning text-dark mono">Semua Orang</span>' : '<span class="badge bg-danger mono">Hanya Admin</span>');
                        const joinBadge = lab.joinable === '2' ? `<span class="badge bg-success mono">Pod ${lab.joinable_emails || '-'}</span>` : (lab.joinable === '1' ? '<span class="badge bg-warning text-dark mono">Semua Orang</span>' : '<span class="badge bg-danger mono">Hanya Admin</span>');
                        const editBadge = lab.editable === '2' ? `<span class="badge bg-success mono">Pod ${lab.editable_emails || '-'}</span>` : (lab.editable === '1' ? '<span class="badge bg-warning text-dark mono">Semua Orang</span>' : '<span class="badge bg-danger mono">Hanya Admin</span>');

                        const ownerStudent = data.students.find(s => s.pod == lab.author);
                        const ownerLabel = ownerStudent ? `${(ownerStudent.name && ownerStudent.name !== 'NULL') ? ownerStudent.name : ownerStudent.username} (Pod ${lab.author})` : `Pod ${lab.author || 'Belum Disetel'}`;

                        rows += `
                        <tr>
                            <td><strong class="text-light mono">${lab.file}</strong><br><small class="text-dim mono">${lab.relative_path}</small></td>
                            <td><span class="badge-pod">${ownerLabel}</span></td>
                            <td>${openBadge}</td>
                            <td>${joinBadge}</td>
                            <td>${editBadge}</td>
                            <td class="text-end">
                                <button class="btn btn-sm btn-dark-outline mono" onclick="promptSetPod('${lab.relative_path}', '${lab.author || ''}')">
                                    SET IZIN
                                </button>
                            </td>
                        </tr>
                        `;
                    });
                    tbody.innerHTML = rows;
                }
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="6" class="text-danger text-center mono">Error: ${err.message}</td></tr>`;
            }
        }

        function onSelectStudentToClone() {
            const sel = document.getElementById('clone-student-select');
            const opt = sel.options[sel.selectedIndex];
            if (opt && opt.value) {
                const name = opt.getAttribute('data-name');
                document.getElementById('clone-student-name').value = name;
            }
        }

        async function promptSetPod(relPath, currentPod) {
            let optionsText = `Pilih nomor Pod Siswa pemilik lab ini:\\n`;
            currentStudents.forEach(s => {
                const sName = (s.name && s.name !== 'NULL') ? s.name : s.username;
                optionsText += `Pod ${s.pod} : ${sName} (NISN: ${s.username})\\n`;
            });
            const sel = prompt(`${optionsText}\\nMasukkan nomor Pod:`, currentPod);
            if (sel !== null && sel.trim() !== '') {
                try {
                    const res = await fetch('/api/labs/set-permission', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            relative_path: relPath,
                            pod_id: sel.trim(),
                            open_mode: '2',
                            join_mode: '2',
                            edit_mode: '2'
                        })
                    });
                    const result = await res.json();
                    if (result.success) {
                        alert("Hak akses lab berhasil diperbarui!");
                        loadRoleLabs();
                    } else {
                        alert("Gagal: " + result.message);
                    }
                } catch (e) {
                    alert("Error: " + e.message);
                }
            }
        }

        async function cloneLabForStudent() {
            const templatePath = document.getElementById('clone-template-select').value.trim();
            const sel = document.getElementById('clone-student-select');
            const podId = sel.value;
            let customName = document.getElementById('clone-student-name').value.trim();

            if (!podId) {
                alert("Harap pilih Siswa Target terlebih dahulu.");
                return;
            }
            if (!customName) {
                alert("Harap tentukan nama file lab.");
                return;
            }

            const roleId = document.getElementById('perm-role-select').value || '2';
            const role = currentRoles.find(r => r.user_role_id == roleId);
            const targetFolder = (role && role.user_role_workspace) ? (role.user_role_workspace.startsWith('/') ? role.user_role_workspace.substring(1) : role.user_role_workspace) : 'Lab Siswa/11 TKJ 2';

            if (!confirm(`Buat lab "${customName}.unl" dari template "${templatePath}" khusus untuk Pod ${podId}?`)) {
                return;
            }

            try {
                const res = await fetch('/api/labs/clone-for-student', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        template_path: templatePath,
                        student_name: customName,
                        pod_id: podId,
                        target_folder: targetFolder
                    })
                });
                const result = await res.json();
                if (result.success) {
                    alert(`Lab berhasil dibuat: ${result.created_file}`);
                    loadRoleLabs();
                    onBatchRoleSelectChange();
                } else {
                    alert("Gagal: " + result.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        // ================= USERS & BULK DELETE =================

        async function loadUsersList() {
            const roleId = document.getElementById('filter-user-role').value;
            const tbody = document.getElementById('users-table-body');
            tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-muted mono"><div class="spinner-border spinner-border-sm me-2"></div>Memuat daftar siswa...</td></tr>';
            document.getElementById('check-all-users').checked = false;
            updateSelectedCount();

            try {
                const url = roleId ? `/api/users?role_id=${roleId}` : '/api/users';
                const res = await fetch(url);
                const data = await res.json();
                if (data.success) {
                    allUsersData = data.users;
                    renderRosterRows(data.users);
                }
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="8" class="text-danger text-center mono">Error: ${err.message}</td></tr>`;
            }
        }

        function renderRosterRows(users) {
            const tbody = document.getElementById('users-table-body');
            let rows = '';
            users.forEach(u => {
                const isAdmin = u.role === '0';
                const statusBadge = u.user_status == '1' ? '<span class="status-pill mono">AKTIF</span>' : '<span class="badge bg-secondary mono">NONAKTIF</span>';
                const sName = (u.name && u.name !== 'NULL') ? u.name : '-';
                const chkBox = isAdmin ? '<span class="text-dim">🔒</span>' : `<input type="checkbox" class="form-check-input user-row-check" value="${u.pod}" data-username="${u.username}" data-name="${sName}" onchange="updateSelectedCount()" style="background-color: #0f172a; border-color: #334155;">`;
                const delBtn = isAdmin ? '' : `<button class="btn btn-sm btn-dark-outline py-0 px-2 text-danger mono" title="Hapus Akun Ini" onclick="deleteSingleUser('${u.pod}', '${u.username}')">✕</button>`;

                rows += `
                <tr class="roster-item" data-search="${u.username} ${sName} ${u.pod}">
                    <td class="text-center">${chkBox}</td>
                    <td><span class="badge-pod">Pod ${u.pod}</span></td>
                    <td><strong class="text-light mono">${u.username}</strong></td>
                    <td class="text-light">${sName}</td>
                    <td><span class="badge bg-secondary mono">Role ${u.role}</span></td>
                    <td><code class="code-tag">${u.folder || '-'}</code></td>
                    <td>${statusBadge}</td>
                    <td class="text-center">${delBtn}</td>
                </tr>
                `;
            });
            tbody.innerHTML = rows;
        }

        function filterRosterTable() {
            const q = document.getElementById('roster-search').value.toLowerCase().trim();
            const rows = document.querySelectorAll('.roster-item');
            rows.forEach(r => {
                const text = r.getAttribute('data-search').toLowerCase();
                r.style.display = text.includes(q) ? '' : 'none';
            });
        }

        function toggleSelectAllUsers(master) {
            const checks = document.querySelectorAll('.user-row-check');
            checks.forEach(c => c.checked = master.checked);
            updateSelectedCount();
        }

        function updateSelectedCount() {
            const checks = document.querySelectorAll('.user-row-check:checked');
            const count = checks.length;
            document.getElementById('selected-users-count').innerText = `${count} DIPILIH`;
            document.getElementById('btn-delete-selected').disabled = (count === 0);
        }

        async function deleteSelectedUsers() {
            const checks = document.querySelectorAll('.user-row-check:checked');
            const podIds = Array.from(checks).map(c => c.value);
            const deleteLabs = document.getElementById('delete-associated-labs').checked;

            if (podIds.length === 0) {
                alert("Harap pilih minimal 1 siswa untuk dihapus.");
                return;
            }

            let msg = `KONFIRMASI: Anda yakin ingin menghapus ${podIds.length} akun siswa yang dipilih dari database PNETLab?`;
            if (deleteLabs) {
                msg += `\\n\\n[PERINGATAN BAHAYA] File lab (.unl) terkait siswa-siswa ini juga AKAN DIHAPUS dari server!`;
            }

            if (!confirm(msg)) {
                return;
            }

            try {
                const res = await fetch('/api/users/delete-bulk', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        pod_ids: podIds,
                        delete_labs: deleteLabs
                    })
                });
                const result = await res.json();
                if (result.success) {
                    let alertMsg = `Berhasil menghapus ${result.deleted_count} akun siswa.`;
                    if (result.deleted_files && result.deleted_files.length > 0) {
                        alertMsg += `\\n${result.deleted_files.length} file lab berhasil dibersihkan.`;
                    }
                    alert(alertMsg);
                    loadOverview();
                    loadUsersList();
                    loadRoleLabs();
                    onBatchRoleSelectChange();
                } else {
                    alert("Gagal: " + result.message);
                }
            } catch (err) {
                alert("Error: " + err.message);
            }
        }

        async function deleteSingleUser(podId, username) {
            const deleteLabs = document.getElementById('delete-associated-labs').checked;
            let msg = `Hapus akun '${username}' (Pod ${podId}) dari PNETLab?`;
            if (deleteLabs) {
                msg += " (File lab siswa ini juga akan dihapus)";
            }
            if (!confirm(msg)) return;

            try {
                const res = await fetch('/api/users/delete-bulk', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        pod_ids: [podId],
                        delete_labs: deleteLabs
                    })
                });
                const result = await res.json();
                if (result.success) {
                    alert(`Akun ${username} berhasil dihapus.`);
                    loadOverview();
                    loadUsersList();
                    loadRoleLabs();
                    onBatchRoleSelectChange();
                } else {
                    alert("Gagal: " + result.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        function openPasteDeleteBox() {
            document.getElementById('paste-delete-box').style.display = 'block';
        }

        function closePasteDeleteBox() {
            document.getElementById('paste-delete-box').style.display = 'none';
        }

        async function submitPasteDelete() {
            const raw = document.getElementById('paste-delete-nisn').value.trim();
            const deleteLabs = document.getElementById('delete-associated-labs').checked;

            if (!raw) {
                alert("Harap masukkan daftar NISN siswa.");
                return;
            }

            const cleanText = raw.replace(/,/g, ' ').replace(/;/g, ' ');
            const nisnList = cleanText.split(/\\s+/).filter(x => x.length > 0);

            if (nisnList.length === 0) {
                alert("Daftar NISN tidak valid.");
                return;
            }

            let msg = `Konfirmasi hapus ${nisnList.length} akun siswa berikut:\\n${nisnList.slice(0, 5).join(', ')}${nisnList.length > 5 ? '...' : ''}`;
            if (deleteLabs) {
                msg += `\\n\\n[PERINGATAN BAHAYA] File lab terkait juga akan ikut dihapus!`;
            }

            if (!confirm(msg)) return;

            try {
                const res = await fetch('/api/users/delete-bulk', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        usernames: nisnList,
                        delete_labs: deleteLabs
                    })
                });
                const result = await res.json();
                if (result.success) {
                    alert(`Berhasil menghapus ${result.deleted_count} akun.`);
                    closePasteDeleteBox();
                    loadOverview();
                    loadUsersList();
                    loadRoleLabs();
                    onBatchRoleSelectChange();
                } else {
                    alert("Gagal: " + result.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        
        let allLabSessionsData = [];

        async function loadLabSessions() {
            const roleEl = document.getElementById('filter-session-role');
            const roleId = roleEl ? roleEl.value : '';
            const tbody = document.getElementById('lab-sessions-body');
            if (tbody) {
                tbody.innerHTML = '<tr><td colspan="10" class="text-center py-4 text-muted mono"><div class="spinner-border spinner-border-sm me-2"></div>Memindai sesi lab yang sedang aktif...</td></tr>';
            }
            const checkAll = document.getElementById('check-all-sessions');
            if (checkAll) checkAll.checked = false;
            updateSelectedSessionsCount();

            try {
                const url = roleId ? `/api/lab-sessions?role_id=${roleId}` : '/api/lab-sessions';
                const res = await fetch(url);
                const data = await res.json();
                if (data.success) {
                    allLabSessionsData = data.sessions;
                    renderActiveLoggedUsers(data.active_users || []);
                    renderSessionRows(data.sessions);
                }
            } catch (err) {
                if (tbody) tbody.innerHTML = `<tr><td colspan="10" class="text-danger text-center mono">Error: ${err.message}</td></tr>`;
            }
        }

        function renderActiveLoggedUsers(users) {
            const tbody = document.getElementById('active-logged-users-body');
            const badge = document.getElementById('active-logged-users-badge');
            if (badge) badge.innerText = `${users.length} USER ONLINE`;
            if (!tbody) return;
            if (!users || users.length === 0) {
                tbody.innerHTML = '<tr><td colspan="8" class="text-center py-3 text-muted mono">Tidak ada user yang sedang login aktif saat ini.</td></tr>';
                return;
            }
            let html = '';
            users.forEach(u => {
                const uName = (u.student_name && u.student_name !== 'NULL') ? u.student_name : '-';
                const roleName = (u.user_role_name && u.user_role_name !== 'NULL') ? u.user_role_name : `Role ${u.role}`;
                const ipAddr = (u.ip && u.ip !== 'NULL') ? u.ip : '-';
                const labCell = u.lab_filename ? `<code class="code-tag">${u.lab_filename}</code>` : '<span class="text-dim mono small">-</span>';
                html += `
                <tr>
                    <td><span class="badge-pod">Pod ${u.pod}</span></td>
                    <td><strong class="text-light mono">${u.username}</strong></td>
                    <td class="text-light">${uName}</td>
                    <td><span class="badge bg-secondary mono">${roleName}</span></td>
                    <td><span class="mono text-info small">${ipAddr}</span></td>
                    <td><span class="mono text-success">${u.login_time_str || '-'}</span></td>
                    <td><span class="mono text-muted small">${u.session_exp_str || '-'}</span></td>
                    <td>${labCell}</td>
                </tr>`;
            });
            tbody.innerHTML = html;
        }

        function renderSessionRows(sessions) {
            const tbody = document.getElementById('lab-sessions-body');
            if (!tbody) return;
            if (!sessions || sessions.length === 0) {
                tbody.innerHTML = '<tr><td colspan="10" class="text-center py-4 text-muted mono">Tidak ada sesi lab yang sedang aktif di kelas ini.</td></tr>';
                return;
            }
            let rows = '';
            sessions.forEach(s => {
                const sName = (s.student_name && s.student_name !== 'NULL') ? s.student_name : '-';
                const chkBox = `<input type="checkbox" class="form-check-input session-row-check" value="${s.lab_session_id}" data-pod="${s.lab_session_pod}" data-name="${sName}" onchange="updateSelectedSessionsCount()" style="background-color: #0f172a; border-color: #334155;">`;
                const statusBadge = s.is_running 
                    ? '<span class="status-pill mono">● MENYALA</span>' 
                    : '<span class="badge bg-secondary mono">○ IDLE</span>';
                const nodesInfo = `<span class="mono fw-bold ${s.running_nodes > 0 ? 'text-success' : 'text-muted'}">${s.running_nodes} / ${s.total_nodes} node</span>`;
                const ipText = (s.ip && s.ip !== 'NULL') ? s.ip : '';
                const lastOn = (s.last_online_str && s.last_online_str !== 'NULL') ? s.last_online_str : '';
                const loginBadge = s.is_user_online
                    ? `<div><span class="status-pill mono" style="font-size:0.65rem;">● ONLINE</span>${ipText ? `<div class="text-dim mono" style="font-size:0.68rem;">${ipText}</div>` : ''}</div>`
                    : `<div><span class="badge bg-secondary mono" style="font-size:0.65rem;">○ OFFLINE</span>${lastOn ? `<div class="text-dim mono" style="font-size:0.68rem;">${lastOn}</div>` : ''}</div>`;

                rows += `
                <tr>
                    <td class="text-center">${chkBox}</td>
                    <td><span class="mono text-info fw-bold">#${s.lab_session_id}</span></td>
                    <td><span class="badge-pod">Pod ${s.lab_session_pod}</span></td>
                    <td><strong class="text-light mono">${s.username || '-'}</strong></td>
                    <td class="text-light">${sName}</td>
                    <td>${loginBadge}</td>
                    <td><code class="code-tag">${s.filename || s.lab_session_path}</code></td>
                    <td>${nodesInfo}</td>
                    <td>${statusBadge}</td>
                    <td class="text-center">
                        <button class="btn btn-sm btn-dark-outline mono text-warning py-0 px-2 me-1" title="Hentikan semua node di lab ini tanpa menutup sesi" onclick="stopSingleSession('${s.lab_session_id}', '${sName}')">🛑 Stop</button>
                        <button class="btn btn-sm btn-dark-outline mono text-danger py-0 px-2" title="Tutup sesi dan bersihkan node/bridge lab ini" onclick="destroySingleSession('${s.lab_session_id}', '${sName}')">⚡ Destroy</button>
                    </td>
                </tr>
                `;
            });
            tbody.innerHTML = rows;
        }

        function toggleSelectAllSessions(master) {
            const checks = document.querySelectorAll('.session-row-check');
            checks.forEach(c => c.checked = master.checked);
            updateSelectedSessionsCount();
        }

        function updateSelectedSessionsCount() {
            const checks = document.querySelectorAll('.session-row-check:checked');
            const count = checks.length;
            const badge = document.getElementById('selected-sessions-count');
            if (badge) badge.innerText = `${count} SESI DIPILIH`;
            const btnStop = document.getElementById('btn-stop-selected');
            const btnDestroy = document.getElementById('btn-destroy-selected');
            if (btnStop) btnStop.disabled = (count === 0);
            if (btnDestroy) btnDestroy.disabled = (count === 0);
        }

        async function stopSingleSession(sessionId, name) {
            if (!confirm(`Hentikan (Stop) node pada sesi #${sessionId} (${name})?`)) {
                return;
            }
            try {
                const res = await fetch('/api/lab-sessions/stop', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({session_ids: [sessionId]})
                });
                const data = await res.json();
                if (data.success) {
                    alert(`Node pada sesi #${sessionId} berhasil dihentikan.`);
                    loadLabSessions();
                    loadOverview();
                } else {
                    alert("Gagal: " + data.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        async function destroySingleSession(sessionId, name) {
            if (!confirm(`TUTUP & BERSIHKAN (Destroy) sesi lab #${sessionId} (${name})?\n\nSesi akan ditutup, node dimatikan, dan temporary state dibersihkan. File lab master siswa tetap utuh.`)) {
                return;
            }
            try {
                const res = await fetch('/api/lab-sessions/destroy', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({session_ids: [sessionId]})
                });
                const data = await res.json();
                if (data.success) {
                    alert(`Sesi #${sessionId} (${name}) berhasil ditutup.`);
                    loadLabSessions();
                    loadOverview();
                } else {
                    alert("Gagal: " + data.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        async function stopSelectedSessions() {
            const checks = document.querySelectorAll('.session-row-check:checked');
            const sids = Array.from(checks).map(c => c.value);
            if (sids.length === 0) return;

            if (!confirm(`Hentikan node pada ${sids.length} sesi lab yang dipilih?\n\nSesi lain yang tidak dipilih (misal siswa yang sedang presentasi) akan tetap menyala normal.`)) {
                return;
            }

            try {
                const res = await fetch('/api/lab-sessions/stop', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({session_ids: sids})
                });
                const data = await res.json();
                if (data.success) {
                    alert(`Berhasil menghentikan node pada ${data.stopped_count} sesi.`);
                    loadLabSessions();
                    loadOverview();
                } else {
                    alert("Gagal: " + data.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        async function destroySelectedSessions() {
            const checks = document.querySelectorAll('.session-row-check:checked');
            const sids = Array.from(checks).map(c => c.value);
            if (sids.length === 0) return;

            if (!confirm(`Tutup & bersihkan (Destroy) ${sids.length} sesi lab yang dipilih?\n\nSiswa yang tidak dipilih akan tetap aman dan tidak terganggu.`)) {
                return;
            }

            try {
                const res = await fetch('/api/lab-sessions/destroy', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({session_ids: sids})
                });
                const data = await res.json();
                if (data.success) {
                    alert(`Berhasil menutup ${data.destroyed_count} sesi.`);
                    loadLabSessions();
                    loadOverview();
                } else {
                    alert("Gagal: " + data.message);
                }
            } catch (e) {
                alert("Error: " + e.message);
            }
        }

        
        

        window.onload = init;
    </script>

    
    </div>

</body>
</html>
"""

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=14725, debug=False)
