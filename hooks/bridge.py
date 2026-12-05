#!/usr/bin/env python3
"""Thin bridge between agent hooks and the display daemon.

Used three ways:
  bridge.py statusline      Claude Code statusLine command (JSON on stdin)
  bridge.py hook            Claude Code hook (JSON on stdin)
  bridge.py codex '<json>'  Codex notify (JSON as argv[1])

In a hub setup this file lives on EVERY machine and forwards events to the
central daemon. Resolution order:
  1. ~/.tidbyt-agents/client.json  {"url": "...", "token": "...", "label": "MBA"}
  2. TIDBYT_AGENT_URL / TIDBYT_TOKEN environment variables
  3. http://127.0.0.1:7777

It must never block the agent: 1s timeout, all errors swallowed.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.request

CFG = os.path.expanduser("~/.tidbyt-agents/client.json")


def load() -> dict:
    cfg = {}
    try:
        with open(CFG) as fh:
            cfg = json.load(fh)
    except Exception:
        pass
    return {
        "url": os.environ.get("TIDBYT_AGENT_URL") or cfg.get("url") or "http://127.0.0.1:7777",
        "token": os.environ.get("TIDBYT_TOKEN") or cfg.get("token") or "",
        "label": cfg.get("label") or os.environ.get("TIDBYT_LABEL") or hostname(),
    }


def hostname() -> str:
    for cmd in (["scutil", "--get", "LocalHostName"], ["hostname"]):
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=1).stdout.decode().strip()
            if out:
                return out.split(".")[0]
        except Exception:
            continue
    return socket.gethostname().split(".")[0]


def post(path: str, payload: dict, timeout: float = 1.0) -> bool:
    cfg = load()
    payload = dict(payload)
    payload.setdefault("host", cfg["label"])
    headers = {"Content-Type": "application/json"}
    if cfg["token"]:
        headers["X-Agent-Token"] = cfg["token"]
    try:
        req = urllib.request.Request(cfg["url"].rstrip("/") + path,
                                     data=json.dumps(payload).encode(),
                                     method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except Exception:
        return False


def statusline(raw: str) -> None:
    try:
        d = json.loads(raw)
    except Exception:
        print("◆")
        return
    post("/claude/status", d)
    model = (d.get("model") or {}).get("display_name") or "claude"
    ctx = d.get("context_window") or {}
    pct = ctx.get("used_percentage")
    cost = (d.get("cost") or {}).get("total_cost_usd") or 0
    bits = [f"◆ {model}"]
    if pct is not None:
        bits.append(f"{int(float(pct))}%")
    bits.append(f"${float(cost):.2f}")
    print(" │ ".join(bits))


def hook(raw: str) -> None:
    try:
        d = json.loads(raw)
    except Exception:
        return
    post("/claude/hook", d)


def codex(arg: str) -> None:
    try:
        d = json.loads(arg)
    except Exception:
        return
    post("/codex/notify", d)


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "codex":
        codex(sys.argv[2] if len(sys.argv) > 2 else "{}")
        return 0
    raw = sys.stdin.read()
    if cmd == "statusline":
        statusline(raw)
    elif cmd == "hook":
        hook(raw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
