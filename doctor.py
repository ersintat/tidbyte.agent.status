#!/usr/bin/env python3
"""Kurulum öncesi/sonrası sağlık kontrolü.

    python3 doctor.py            # bu makine hub mı, client mı?
    python3 doctor.py --role client

Zorunlu bir kontrol kırmızıysa ekran çalışmaz; sarılar uyarıdır.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.expanduser("~/.tidbyt-agents/config.json")
CLIENT = os.path.expanduser("~/.tidbyt-agents/client.json")
SETTINGS = os.path.expanduser("~/.claude/settings.json")
BRIDGE = os.path.join(ROOT, "hooks", "bridge.py")

OK, WARN, BAD = "OK ", "UYARI", "HATA"
results = []


def add(level, name, detail=""):
    results.append((level, name, detail))
    print(f"[{level}] {name}" + (f" — {detail}" if detail else ""))


def check_python():
    v = sys.version_info
    if v >= (3, 9):
        add(OK, "python", f"{v.major}.{v.minor}.{v.micro} ({sys.executable})")
    else:
        add(BAD, "python", f"{v.major}.{v.minor} çok eski; 3.9+ gerekli")


def check_pillow():
    try:
        import PIL
        from PIL import Image, ImageDraw  # noqa: F401
        add(OK, "Pillow", PIL.__version__)
    except Exception as exc:
        add(BAD, "Pillow", f"{exc} → python3 -m pip install --user pillow")


def check_zstd(role):
    p = shutil.which("zstd")
    if p:
        add(OK, "zstd", p)
    elif role == "hub":
        add(WARN, "zstd", "Codex token'ları okunamaz → brew install zstd")


def check_files():
    missing = [f for f in ("src/render.py", "src/collect.py", "src/daemon.py",
                           "hooks/bridge.py") if not os.path.exists(os.path.join(ROOT, f))]
    if missing:
        add(BAD, "proje dosyaları", "eksik: " + ", ".join(missing))
    else:
        add(OK, "proje dosyaları", ROOT)


def check_claude(role):
    if not os.path.exists(SETTINGS):
        add(BAD, "Claude settings", f"{SETTINGS} yok — claude en az bir kez açılmalı")
        return
    try:
        d = json.load(open(SETTINGS))
    except Exception as exc:
        add(BAD, "Claude settings", f"okunamadı: {exc}")
        return
    hooks = json.dumps(d.get("hooks", {}))
    # "/hooks/bridge.py" — başka bir aracın beyin_v3_bridge.py'siyle karışmasın
    has_hooks = "/hooks/bridge.py" in hooks
    has_status = "/hooks/bridge.py" in json.dumps(d.get("statusLine", {}))
    if has_hooks and has_status:
        add(OK, "Claude hook + statusLine", "kurulu (oturumu yeniden başlatın)")
    elif has_hooks or has_status:
        add(WARN, "Claude hook + statusLine", "sadece biri kurulu → install.py tekrar")
    else:
        add(BAD, "Claude hook + statusLine", "yok → python3 install.py --role ... --apply")


def check_hub_cfg():
    if not os.path.exists(CFG):
        add(BAD, "hub config", f"{CFG} yok → install.py --role hub --apply")
        return
    c = json.load(open(CFG))
    token = (c.get("daemon") or {}).get("token") or ""
    key = (c.get("device") or {}).get("api_token") or ""
    dev = (c.get("device") or {}).get("device_id") or ""
    add(OK if token else BAD, "daemon token", "üretilmiş" if token else "yok")
    if key and dev:
        add(OK, "Tidbyt kimliği", f"device_id {dev[:8]}…")
    else:
        add(BAD, "Tidbyt kimliği", "api_token/device_id boş → Tidbyt uygulaması › Settings › API")

    # internet + API erişimi
    try:
        import urllib.request
        req = urllib.request.Request("https://api.tidbyt.com/v0/devices",
                                     headers={"Authorization": f"Bearer {key or 'x'}"})
        try:
            urllib.request.urlopen(req, timeout=6)
            add(OK, "api.tidbyt.com", "erişilebilir")
        except urllib.error.HTTPError as e:
            add(OK if e.code in (401, 403) else WARN, "api.tidbyt.com", f"HTTP {e.code} (ulaşıldı)")
    except Exception as exc:
        add(BAD, "api.tidbyt.com", f"erişilemiyor: {exc}")

    ip = (c.get("device") or {}).get("ip") or ""
    if ip:
        s = socket.socket()
        s.settimeout(2)
        try:
            s.connect((ip, int((c.get("device") or {}).get("port") or 31337)))
            add(OK, "cihaz LAN API", f"{ip}:31337 açık")
        except Exception:
            add(WARN, "cihaz LAN API", f"{ip}:31337 kapalı (bulut modu kullanılacak)")
        finally:
            s.close()


def check_port(cfg=None):
    port = 7777
    if cfg and os.path.exists(CFG):
        port = (json.load(open(CFG)).get("daemon") or {}).get("port") or 7777
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", port))
        add(OK, f"port {port}", "boş (daemon başlatılabilir)")
    except OSError:
        # zaten çalışıyor olabilir
        try:
            import urllib.request
            urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2)
            add(OK, f"port {port}", "daemon çalışıyor")
        except Exception:
            add(WARN, f"port {port}", "başka bir süreç kullanıyor")
    finally:
        s.close()


def check_dsh_plugin():
    root = os.path.expanduser("~/.dsh/profiles")
    found = []
    if os.path.isdir(root):
        for prof in sorted(os.listdir(root)):
            try:
                d = json.load(open(os.path.join(root, prof, "package.json")))
            except Exception:
                continue
            if "@ersintat/dsh-tidbyt-agents" in (d.get("dependencies") or {}):
                found.append(prof)
    if found:
        add(OK, "DSH eklentisi", "profil: " + ", ".join(found))
    else:
        add(WARN, "DSH eklentisi", "kurulu değil → dsh-plugin/ klasörünü Plugins › Add plugin ile ekleyin")


def check_client():
    if not os.path.exists(CLIENT):
        add(BAD, "client config", "yok → install.py --role client --hub ... --token ...")
        return
    c = json.load(open(CLIENT))
    url = c.get("url") or ""
    add(OK if url else BAD, "hub adresi", url)
    add(OK if c.get("token") else BAD, "hub token", "var" if c.get("token") else "yok")
    try:
        host, _, port = url.split("//")[-1].partition(":")
        port = int(port.split("/")[0] or 80)
        s = socket.socket(); s.settimeout(3)
        s.connect((host, port)); s.close()
        add(OK, "hub erişimi", f"{host}:{port} açık")
    except Exception as exc:
        add(BAD, "hub erişimi", f"{url} → {exc}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["hub", "client", "auto"], default="auto")
    a = ap.parse_args()
    role = a.role
    if role == "auto":
        role = "client" if os.path.exists(CLIENT) and not os.path.exists(CFG) else "hub"
    print(f"Rol: {role}   Proje: {ROOT}\n")
    check_python()
    check_pillow()
    check_files()
    check_claude(role)
    check_dsh_plugin()
    if role == "hub":
        check_zstd(role)
        check_hub_cfg()
        check_port()
    else:
        check_client()
    bad = sum(1 for l, _, _ in results if l == BAD)
    warn = sum(1 for l, _, _ in results if l == WARN)
    print(f"\n{bad} hata, {warn} uyarı")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
