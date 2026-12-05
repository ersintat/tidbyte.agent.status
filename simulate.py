#!/usr/bin/env python3
"""Drive the daemon with a realistic Claude Code session, for testing.

    python3 simulate.py            # plays a ~12s scripted session
    python3 simulate.py --fast
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:7777"


def post(path, obj):
    req = urllib.request.Request(BASE + path, data=json.dumps(obj).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.loads(r.read())
    except Exception as exc:
        print("  !", exc)
        return {}


def status(tin, tout, cost, pct, lines_added=0, lines_removed=0):
    return {
        "session_id": "sim-1",
        "cwd": "/Users/you/project",
        "model": {"id": "claude-sonnet-5-5", "display_name": "Sonnet 5.5"},
        "workspace": {"current_dir": "/Users/you/project",
                      "project_dir": "/Users/you/project"},
        "cost": {"total_cost_usd": cost, "total_duration_ms": 372000,
                 "total_lines_added": lines_added, "total_lines_removed": lines_removed},
        "context_window": {"total_input_tokens": tin, "total_output_tokens": tout,
                           "context_window_size": 200000, "used_percentage": pct,
                           "current_usage": {"input_tokens": tin, "output_tokens": tout}},
    }


def main():
    fast = "--fast" in sys.argv
    d = 0.4 if fast else 1.2

    def step(label, path, obj):
        print(f"→ {label}")
        post(path, obj)
        time.sleep(d)

    step("session start", "/claude/hook", {"hook_event_name": "SessionStart",
                                          "session_id": "sim-1", "cwd": "/Users/you/project"})
    step("prompt", "/claude/hook", {"hook_event_name": "UserPromptSubmit", "session_id": "sim-1"})
    step("status 12k", "/claude/status", status(8_400, 1_200, 0.03, 5))
    step("thinking", "/claude/status", status(9_100, 1_800, 0.05, 6))
    step("bash", "/claude/hook", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                  "tool_input": {"command": "npm run build"}, "session_id": "sim-1"})
    step("bash done", "/claude/hook", {"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "sim-1"})
    step("status 24k", "/claude/status", status(18_900, 5_400, 0.11, 12, 42, 7))
    step("edit", "/claude/hook", {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                  "tool_input": {"file_path": "/Users/you/project/src/screens.tsx"}, "session_id": "sim-1"})
    step("status 48k", "/claude/status", status(38_000, 9_800, 0.22, 24, 96, 14))
    step("approval", "/claude/hook", {"hook_event_name": "Notification",
                                      "message": "Claude needs your permission to use Bash", "session_id": "sim-1"})
    step("thinking again", "/claude/hook", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                            "tool_input": {"command": "pytest -q"}, "session_id": "sim-1"})
    step("status 96k", "/claude/status", status(78_000, 18_400, 0.42, 34, 142, 23))
    step("stop", "/claude/hook", {"hook_event_name": "Stop", "session_id": "sim-1"})
    print("── final state ──")
    try:
        with urllib.request.urlopen(BASE + "/state", timeout=2) as r:
            data = json.loads(r.read())
        key = next((k for k in data if k.endswith("|claude")), None)
        print(json.dumps(data[key] if key else data, indent=2)[:900])
    except Exception as exc:
        print("!", exc)


if __name__ == "__main__":
    main()
