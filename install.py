#!/usr/bin/env python3
"""Wire the hooks into Claude Code and Codex.

İki rol var:

  hub     — ekranı süren makine. Daemon burada çalışır, cihaza push eder.
            python3 install.py --role hub --apply

  client  — sadece olay gönderen makine (daemon yok).
            python3 install.py --role client --hub http://192.168.1.50:7777 \
                --token <HUB_TOKEN> --label MBA --apply

Her iki rol de ~/.claude/settings.json'a hook + statusLine yazar (yedekli).
Codex notify satırı yazılmaz, ekrana basılır (mevcut notify'ı ezmemek için).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
BRIDGE = os.path.join(ROOT, "hooks", "bridge.py")
PY = sys.executable or "python3"
HOME_CFG = os.path.expanduser("~/.tidbyt-agents")
CFG = os.path.join(HOME_CFG, "config.json")
CLIENT_CFG = os.path.join(HOME_CFG, "client.json")
CLAUDE_SETTINGS = os.path.expanduser("~/.claude/settings.json")

HOOK_EVENTS = ["PreToolUse", "PostToolUse", "Notification", "Stop",
               "SubagentStop", "SessionStart", "UserPromptSubmit", "SessionEnd"]


def merged_settings(cur: dict, extra_env: dict[str, str] | None = None) -> dict:
    out = json.loads(json.dumps(cur))
    env = " ".join(f'{k}="{v}"' for k, v in (extra_env or {}).items())
    prefix = env + " " if env else ""
    hook = f'{prefix}"{PY}" "{BRIDGE}" hook'
    status = f'{prefix}"{PY}" "{BRIDGE}" statusline'

    hooks = out.setdefault("hooks", {})
    for ev in HOOK_EVENTS:
        entries = hooks.setdefault(ev, [])
        entries[:] = [e for e in entries if "bridge.py" not in json.dumps(e)]
        entries.append({"matcher": "*", "hooks": [{"type": "command", "command": hook}]})
    out["statusLine"] = {"type": "command", "command": status}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["hub", "client"], default="hub")
    ap.add_argument("--hub", default="", help="client: hub adresi, ör. http://192.168.1.50:7777")
    ap.add_argument("--token", default="", help="client: hub token'ı")
    ap.add_argument("--label", default="", help="client: ekranda görünecek kısa makine adı (ör. MBA)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="varsayılan; hiçbir şey yazmaz")
    ap.add_argument("--quiet", action="store_true", help="ayar dökümünü basma")
    a = ap.parse_args()
    dry = not a.apply

    cur = {}
    if os.path.exists(CLAUDE_SETTINGS):
        try:
            cur = json.load(open(CLAUDE_SETTINGS))
        except Exception as exc:
            print(f"! {CLAUDE_SETTINGS} okunamadı: {exc}")
            return 1

    if a.role == "hub":
        cfg = {}
        if os.path.exists(CFG):
            cfg = json.load(open(CFG))
        cfg.setdefault("device", {})
        for k, v in (("mode", "cloud"), ("api_token", ""), ("device_id", ""),
                     ("ip", "192.168.1.25"), ("port", 31337)):
            cfg["device"].setdefault(k, v)
        cfg.setdefault("daemon", {"port": 7777})
        cfg["daemon"].setdefault("port", 7777)
        cfg["daemon"].setdefault("bind", "0.0.0.0")
        if not cfg["daemon"].get("token"):
            cfg["daemon"]["token"] = secrets.token_urlsafe(16)
        cfg.setdefault("display", {"primary_secs": 7, "stats_secs": 4,
                                   "min_push_secs": 4.0, "done_hold_secs": 8,
                                   "idle_after_secs": 90})
        new = merged_settings(cur)
        print("—— HUB ——————————————————————————————")
        print(f"config: {CFG}")
        print(json.dumps(cfg, indent=2))
        print("\nDiğer makinelerde çalıştırılacak komut:")
        print(f"  python3 install.py --role client --hub http://<BU_MAKINE_IP>:7777 "
              f"--token {cfg['daemon']['token']} --label MBA --apply")
    else:
        if not a.hub or not a.token:
            print("client için --hub ve --token zorunlu")
            return 2
        label = a.label or os.uname().nodename.split(".")[0][:8]
        client = {"url": a.hub.rstrip("/"), "token": a.token, "label": label}
        new = merged_settings(cur, {"TIDBYT_AGENT_URL": client["url"], "TIDBYT_TOKEN": client["token"]})
        print("—— CLIENT ————————————————————————————")
        print(f"client config: {CLIENT_CFG}")
        print(json.dumps(client, indent=2))
        print("\nNot: hook komutuna env değişkenleri de gömüldü, client.json opsiyonel.")

    if not a.quiet:
        print("\n—— Claude Code ────────────────────────")
        print(f"settings: {CLAUDE_SETTINGS}")
        print(json.dumps({"statusLine": new["statusLine"],
                          "hooks": {k: v[:1] for k, v in new["hooks"].items()}}, indent=2)[:1200])
        print("\n—— Codex (opsiyonel) ──────────────────")
        print('~/.codex/config.toml:')
        print(f'  notify = ["{PY}", "{BRIDGE}", "codex"]')
    else:
        print(f"hook'lar yazıldı: {CLAUDE_SETTINGS}")

    if dry:
        print("\n(dry-run — yazmak için --apply)")
        return 0

    os.makedirs(HOME_CFG, exist_ok=True)
    os.makedirs(os.path.dirname(CLAUDE_SETTINGS), exist_ok=True)
    if os.path.exists(CLAUDE_SETTINGS):
        bak = CLAUDE_SETTINGS + time.strftime(".bak-%Y%m%d-%H%M%S")
        shutil.copyfile(CLAUDE_SETTINGS, bak)
        print(f"backup: {bak}")
    json.dump(new, open(CLAUDE_SETTINGS, "w"), indent=2)
    if a.role == "hub":
        json.dump(cfg, open(CFG, "w"), indent=2)
        print(f"yazıldı. Başlat: python3 {os.path.join(ROOT, 'src', 'daemon.py')}")
    else:
        json.dump(client, open(CLIENT_CFG, "w"), indent=2)
        print("yazıldı. Daemon çalıştırma — olaylar hub'a gidecek.")
    print("Claude Code'u yeniden açın (hook'lar oturum başında okunur).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
