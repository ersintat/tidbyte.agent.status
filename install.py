#!/usr/bin/env python3
"""Wire the hooks into Claude Code and Codex.

There are two roles:

  hub     — the machine that drives the display. The daemon runs here and
            pushes to the device.
            python3 install.py --role hub --apply

  client  — a machine that only sends events (no daemon).
            python3 install.py --role client --hub http://192.168.1.50:7777 \
                --token <HUB_TOKEN> --label MBA --apply

Both roles write hooks + statusLine into ~/.claude/settings.json (with a backup).
The Codex notify line is not written but printed, so an existing notify command
is never overwritten.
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
    ap.add_argument("--hub", default="", help="client: hub address, e.g. http://192.168.1.50:7777")
    ap.add_argument("--token", default="", help="client: hub token")
    ap.add_argument("--label", default="", help="client: short machine label shown on the display (e.g. MBA)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="default; writes nothing")
    ap.add_argument("--quiet", action="store_true", help="do not print the settings dump")
    a = ap.parse_args()
    dry = not a.apply

    cur = {}
    if os.path.exists(CLAUDE_SETTINGS):
        try:
            cur = json.load(open(CLAUDE_SETTINGS))
        except Exception as exc:
            print(f"! could not read {CLAUDE_SETTINGS}: {exc}")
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
        shown = json.loads(json.dumps(cfg))
        if (shown.get("device") or {}).get("api_token"):
            shown["device"]["api_token"] = "*** (hidden)"
        print(json.dumps(shown, indent=2))
        print("\nCommand to run on other machines:")
        print(f"  python3 install.py --role client --hub http://<HUB_IP>:7777 "
              f"--token {cfg['daemon']['token']} --label MBA --apply")
    else:
        if not a.hub or not a.token:
            print("--hub and --token are required for the client role")
            return 2
        label = a.label or os.uname().nodename.split(".")[0][:8]
        client = {"url": a.hub.rstrip("/"), "token": a.token, "label": label}
        new = merged_settings(cur, {"TIDBYT_AGENT_URL": client["url"], "TIDBYT_TOKEN": client["token"]})
        print("—— CLIENT ————————————————————————————")
        print(f"client config: {CLIENT_CFG}")
        print(json.dumps(client, indent=2))
        print("\nNote: env vars are embedded in the hook command; client.json is optional.")

    if not a.quiet:
        print("\n—— Claude Code ────────────────────────")
        print(f"settings: {CLAUDE_SETTINGS}")
        print(json.dumps({"statusLine": new["statusLine"],
                          "hooks": {k: v[:1] for k, v in new["hooks"].items()}}, indent=2)[:1200])
        print("\n—— Codex (opsiyonel) ──────────────────")
        print('~/.codex/config.toml:')
        print(f'  notify = ["{PY}", "{BRIDGE}", "codex"]')
    else:
        print(f"hooks written: {CLAUDE_SETTINGS}")

    if dry:
        print("\n(dry-run — pass --apply to write)")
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
        print(f"written. Start: python3 {os.path.join(ROOT, 'src', 'daemon.py')}")
    else:
        json.dump(client, open(CLIENT_CFG, "w"), indent=2)
        print("written. Do not run the daemon — events go to the hub.")
    print("Restart Claude Code (hooks are read at session start).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
