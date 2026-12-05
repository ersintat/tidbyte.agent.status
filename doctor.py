#!/usr/bin/env python3
"""Pre/post-install health check.

    python3 doctor.py            # is this machine a hub or a client?
    python3 doctor.py --role client

If a required check fails the display will not work; warnings are yellow.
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

OK, WARN, BAD = "OK  ", "WARN", "FAIL"
results = []


def add(level, name, detail=""):
    results.append((level, name, detail))
    print(f"[{level}] {name}" + (f" — {detail}" if detail else ""))


def check_python():
    v = sys.version_info
    if v >= (3, 9):
        add(OK, "python", f"{v.major}.{v.minor}.{v.micro} ({sys.executable})")
    else:
        add(BAD, "python", f"{v.major}.{v.minor} too old; 3.9+ required")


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
        add(WARN, "zstd", "Codex tokens cannot be read → brew install zstd")


def check_files():
    missing = [f for f in ("src/render.py", "src/collect.py", "src/daemon.py",
                           "hooks/bridge.py") if not os.path.exists(os.path.join(ROOT, f))]
    if missing:
        add(BAD, "project files", "missing: " + ", ".join(missing))
    else:
        add(OK, "project files", ROOT)


def check_claude(role):
    if not os.path.exists(SETTINGS):
        add(BAD, "Claude settings", f"{SETTINGS} missing — open claude at least once")
        return
    try:
        d = json.load(open(SETTINGS))
    except Exception as exc:
        add(BAD, "Claude settings", f"could not read: {exc}")
        return
    hooks = json.dumps(d.get("hooks", {}))
    # "/hooks/bridge.py" — do not confuse it with another tool's bridge file
    has_hooks = "/hooks/bridge.py" in hooks
    has_status = "/hooks/bridge.py" in json.dumps(d.get("statusLine", {}))
    if has_hooks and has_status:
        add(OK, "Claude hook + statusLine", "installed (restart the session)")
    elif has_hooks or has_status:
        add(WARN, "Claude hook + statusLine", "only one of them is installed → run install.py again")
    else:
        add(BAD, "Claude hook + statusLine", "missing → python3 install.py --role ... --apply")


def check_hub_cfg():
    if not os.path.exists(CFG):
        add(BAD, "hub config", f"{CFG} missing → install.py --role hub --apply")
        return
    c = json.load(open(CFG))
    token = (c.get("daemon") or {}).get("token") or ""
    key = (c.get("device") or {}).get("api_token") or ""
    dev = (c.get("device") or {}).get("device_id") or ""
    add(OK if token else BAD, "daemon token", "generated" if token else "missing")
    if key and dev:
        add(OK, "Tidbyt credentials", f"device_id {dev[:8]}…")
    else:
        add(BAD, "Tidbyt credentials", "api_token/device_id empty → Tidbyt app › Settings › API")

    # internet + API access
    try:
        import urllib.request
        req = urllib.request.Request("https://api.tidbyt.com/v0/devices",
                                     headers={"Authorization": f"Bearer {key or 'x'}"})
        try:
            urllib.request.urlopen(req, timeout=6)
            add(OK, "api.tidbyt.com", "reachable")
        except urllib.error.HTTPError as e:
            add(OK if e.code in (401, 403) else WARN, "api.tidbyt.com", f"HTTP {e.code} (reached)")
    except Exception as exc:
        add(BAD, "api.tidbyt.com", f"unreachable: {exc}")

    ip = (c.get("device") or {}).get("ip") or ""
    if ip:
        s = socket.socket()
        s.settimeout(2)
        try:
            s.connect((ip, int((c.get("device") or {}).get("port") or 31337)))
            add(OK, "device LAN API", f"{ip}:31337 open")
        except Exception:
            add(WARN, "device LAN API", f"{ip}:31337 closed (cloud mode will be used)")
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
        add(OK, f"port {port}", "free (the daemon can start)")
    except OSError:
        # it may already be running
        try:
            import urllib.request
            urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2)
            add(OK, f"port {port}", "daemon running")
        except Exception:
            add(WARN, f"port {port}", "used by another process")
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
        add(OK, "DSH plugin", "profile: " + ", ".join(found))
    else:
        add(WARN, "DSH plugin", "not installed → add dsh-plugin/ via Plugins › Add plugin")


def check_client():
    if not os.path.exists(CLIENT):
        add(BAD, "client config", "missing → install.py --role client --hub ... --token ...")
        return
    c = json.load(open(CLIENT))
    url = c.get("url") or ""
    add(OK if url else BAD, "hub address", url)
    add(OK if c.get("token") else BAD, "hub token", "set" if c.get("token") else "missing")
    try:
        host, _, port = url.split("//")[-1].partition(":")
        port = int(port.split("/")[0] or 80)
        s = socket.socket(); s.settimeout(3)
        s.connect((host, port)); s.close()
        add(OK, "hub reachability", f"{host}:{port} open")
    except Exception as exc:
        add(BAD, "hub reachability", f"{url} → {exc}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["hub", "client", "auto"], default="auto")
    a = ap.parse_args()
    role = a.role
    if role == "auto":
        role = "client" if os.path.exists(CLIENT) and not os.path.exists(CFG) else "hub"
    print(f"Role: {role}   Project: {ROOT}\n")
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
    print(f"\n{bad} error(s), {warn} warning(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
