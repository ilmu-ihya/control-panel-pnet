"""
Deploy controller to PNETLab server and setup systemd service on port 14725
"""
from pnet_ssh import PnetSSH
import time

def deploy():
    print("[*] Connecting to PNETLab...")
    ssh = PnetSSH()

    print("[*] Creating /opt/pnet-controller...")
    ssh.exec("mkdir -p /opt/pnet-controller")

    print("[*] Uploading app.py...")
    ssh.upload_file("c:\\Aplikasi\\PNETLab\\server_app\\app.py", "/opt/pnet-controller/app.py")
    ssh.exec("chmod +x /opt/pnet-controller/app.py")

    print("[*] Creating systemd service: pnet-controller.service...")
    service_content = """[Unit]
Description=PNETLab Web Controller Panel (Port 14725)
After=network.target mysql.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/pnet-controller
ExecStart=/usr/bin/python3 /opt/pnet-controller/app.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""
    # Write systemd service file
    ssh.exec(f"cat << 'EOF' > /etc/systemd/system/pnet-controller.service\n{service_content}\nEOF")

    print("[*] Reloading systemd and enabling service...")
    ssh.exec("systemctl daemon-reload")
    ssh.exec("systemctl enable pnet-controller")
    ssh.exec("systemctl restart pnet-controller")

    time.sleep(2)

    print("[*] Checking service status...")
    status = ssh.exec("systemctl status pnet-controller --no-pager")
    print(status["stdout"])

    print("[*] Checking port 14725 listener...")
    port_check = ssh.exec("netstat -tuln | grep 14725")
    print("Port check:", port_check["stdout"])

    ssh.close()
    print("[✓] Deployment complete!")

if __name__ == "__main__":
    deploy()

