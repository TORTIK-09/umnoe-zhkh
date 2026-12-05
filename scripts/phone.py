"""Запуск «Домового» для телефона в той же сети Wi-Fi (спека 6, раздел «Что нужно доделать на сервере», пункт 3).

    python scripts/phone.py            # порт 8443
    python scripts/phone.py --port 9443

Что делает:
  1. находит адрес этого компьютера в локальной сети;
  2. один раз выпускает самоподписанный сертификат на этот адрес (data/cert/, в репозиторий не попадает) —
     без HTTPS телефон не даст установить приложение и не пустит к камере;
  3. разрешает серверу отвечать по этому адресу (DOMOVOY_ALLOWED_HOSTS) и запускает его на всех интерфейсах.

На телефоне: откройте напечатанный адрес, согласитесь с предупреждением о сертификате (он свой, не из
удостоверяющего центра), войдите, затем в меню браузера — «Установить приложение» / «На экран „Домой“».
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CERT_DIR = ROOT / "data" / "cert"


def lan_ip() -> str:
    """Адрес компьютера в сети Wi-Fi или проводной сети. Адреса VPN, Docker и виртуальных интерфейсов пропускаются:
    телефон в той же сети Wi-Fi до них не достучится."""
    skip = ("lo", "docker", "br-", "veth", "ppp", "tun", "tap", "wg", "virbr", "vmnet", "zt", "tailscale")
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4 and not parts[1].startswith(skip) and "/" in parts[3]:
                return parts[3].split("/")[0]                      # у адреса сети есть маска; у VPN (точка-точка) её нет
    except (OSError, subprocess.SubprocessError):
        pass
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def ensure_cert(ip: str) -> tuple[Path, Path]:
    key, crt = CERT_DIR / f"{ip}.key.pem", CERT_DIR / f"{ip}.crt.pem"
    if key.is_file() and crt.is_file():
        return key, crt
    if not shutil.which("openssl"):
        sys.exit("Нужна программа openssl, чтобы выпустить сертификат (в Windows она есть в составе Git).")
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-keyout", str(key), "-out", str(crt),
         "-subj", "/CN=Domovoy", "-addext", f"subjectAltName=IP:{ip},IP:127.0.0.1,DNS:localhost"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        key.chmod(0o600)
    except OSError:
        pass
    return key, crt


def main() -> None:
    ap = argparse.ArgumentParser(description="«Домовой» для телефона в локальной сети, по HTTPS")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--ip", default="", help="адрес этого компьютера в нужной сети, если он определился неверно")
    ap.add_argument("--check", action="store_true", help="только показать адрес и выпустить сертификат, сервер не запускать")
    args = ap.parse_args()
    ip = args.ip.strip() or lan_ip()
    key, crt = ensure_cert(ip)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(["core", "."])
    env["PYTHONUTF8"] = "1"
    hosts = {h.strip() for h in env.get("DOMOVOY_ALLOWED_HOSTS", "").split(",") if h.strip()} | {ip}
    env["DOMOVOY_ALLOWED_HOSTS"] = ",".join(sorted(hosts))
    print(f"\nОткройте на телефоне (та же сеть Wi-Fi):  https://{ip}:{args.port}/\n"
          "Браузер предупредит о сертификате — он свой, выпущен этим компьютером; согласитесь и продолжайте.\n"
          "Установка: меню браузера → «Установить приложение» (Android) или «Поделиться → На экран „Домой“» (iPhone).\n")
    if args.check:
        return
    os.chdir(ROOT)
    os.execvpe(sys.executable, [sys.executable, "-m", "uvicorn", "api.app:app_factory", "--factory", "--host", "0.0.0.0",
                                "--port", str(args.port), "--ssl-keyfile", str(key), "--ssl-certfile", str(crt),
                                "--log-level", "warning"], env)


if __name__ == "__main__":
    main()
