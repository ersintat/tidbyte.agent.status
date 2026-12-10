#!/usr/bin/env python3
"""Data collectors: Claude Code hooks/statusline + transcripts, Codex rollouts.

Everything here is defensive: hook payloads change between releases, so every
field access has a fallback and a parse failure never breaks a push.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import Any, Dict, Optional

CLAUDE_DIR = os.path.expanduser("~/.claude")
CODEX_DIR = os.path.expanduser("~/.codex")

# Tools whose payload carries a human-meaningful file/command/pattern
_PATH_KEYS = ("file_path", "path", "notebook_path", "filePath")
_CMD_KEYS = ("command", "cmd")
_PAT_KEYS = ("pattern", "query", "url", "prompt", "description")


def _first(d: Dict[str, Any], keys) -> str:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def short_path(p: str, keep: int = 22) -> str:
    """Last path components, trimmed to fit a 64px line."""
    p = p.replace(os.path.expanduser("~"), "~").strip()
    if len(p) <= keep:
        return p
    parts = [x for x in p.split(os.sep) if x]
    out = parts[-1] if parts else p
    for part in reversed(parts[:-1]):
        cand = part + "/" + out
        if len(cand) > keep:
            break
        out = cand
    return out


def tool_detail(tool: str, inp: Dict[str, Any]) -> tuple[str, str]:
    """(primary line, secondary line) for the TOOL screen."""
    t = (tool or "").lower()
    if t in ("bash", "shell", "terminal", "exec_command"):
        cmd = _first(inp, _CMD_KEYS)
        cmd = re.sub(r"\s+", " ", cmd)
        if len(cmd) > 19:
            cmd = cmd[:18]
        return cmd or "command", ""
    if t in ("edit", "write", "multiedit", "str_replace_editor", "apply_patch"):
        return short_path(_first(inp, _PATH_KEYS)), ""
    if t in ("read", "notebookread"):
        return short_path(_first(inp, _PATH_KEYS)), ""
    if t in ("grep", "glob", "search"):
        return _first(inp, _PAT_KEYS)[:20], ""
    if t in ("webfetch", "websearch", "fetch"):
        return _first(inp, _PAT_KEYS)[:20], ""
    if t in ("task", "agent"):
        return _first(inp, ("description", "prompt"))[:20], ""
    return _first(inp, _PAT_KEYS)[:20] or t, ""


# ---------------------------------------------------------------- Claude Code
def parse_claude_hook(payload: Dict[str, Any]) -> Dict[str, Any]:
    ev = payload.get("hook_event_name") or payload.get("hookEventName") or ""
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    inp = payload.get("tool_input") or payload.get("toolInput") or {}
    if isinstance(inp, str):
        try:
            inp = json.loads(inp)
        except Exception:
            inp = {}
    out: Dict[str, Any] = {
        "agent": "claude",
        "session": payload.get("session_id") or payload.get("sessionId") or "",
        "cwd": payload.get("cwd") or "",
        "event": ev,
        "tool": tool,
    }
    if ev == "PreToolUse":
        d, sub = tool_detail(tool, inp if isinstance(inp, dict) else {})
        out.update(phase="tool", detail=d, subdetail=sub)
    elif ev == "PostToolUse":
        out.update(phase="thinking", detail="", subdetail="")
    elif ev == "Notification":
        msg = str(payload.get("message") or "")
        out.update(phase="approval", detail=msg[:20], subdetail="")
    elif ev in ("Stop", "SubagentStop"):
        out.update(phase="done", detail="", subdetail="")
    elif ev == "SessionStart":
        out.update(phase="idle", detail="", subdetail="", reset_turn=True)
    elif ev == "SessionEnd":
        out.update(phase="idle", detail="", subdetail="", ended=True)
    elif ev == "UserPromptSubmit":
        out.update(phase="thinking", detail="", subdetail="", reset_turn=True)
    elif ev:
        out.update(phase="thinking")
    return out


def parse_statusline(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Claude Code statusline JSON -> token/cost/context fields."""
    cost = payload.get("cost") or {}
    ctx = payload.get("context_window") or {}
    model = payload.get("model") or {}
    ws = payload.get("workspace") or {}
    usage = ctx.get("current_usage") or {}

    def num(v, d=0):
        try:
            return int(v)
        except Exception:
            return d

    tokens_in = num(ctx.get("total_input_tokens"))
    tokens_out = num(ctx.get("total_output_tokens"))
    if not tokens_in and not tokens_out:
        tokens_in = num(usage.get("input_tokens")) + num(usage.get("cache_read_input_tokens")) + num(usage.get("cache_creation_input_tokens"))
        tokens_out = num(usage.get("output_tokens"))
    pct = ctx.get("used_percentage")
    if pct is None:
        size = num(ctx.get("context_window_size"), 200_000) or 200_000
        pct = round(100.0 * (tokens_in + tokens_out) / size, 1)
    rl = payload.get("rate_limits") or {}
    quota = {}
    five = (rl.get("five_hour") or {}).get("used_percentage")
    seven = (rl.get("seven_day") or {}).get("used_percentage")
    if five is not None:
        quota["session"] = max(0.0, min(1.0, float(five) / 100.0))
    if seven is not None:
        quota["week"] = max(0.0, min(1.0, float(seven) / 100.0))

    return {
        "agent": "claude",
        "quota": quota,
        "model": model.get("display_name") or model.get("id") or "",
        "project": os.path.basename(ws.get("project_dir") or ws.get("current_dir") or payload.get("cwd") or ""),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": float(cost.get("total_cost_usd") or 0.0),
        "context_pct": max(0.0, min(1.0, float(pct) / 100.0)),
        "ctx_size": num(ctx.get("context_window_size"), 200_000) or 200_000,
        "ctx_used": num(ctx.get("used_percentage")) and 0 or (tokens_in + tokens_out),
        "files_added": num(cost.get("total_lines_added")),
        "files_removed": num(cost.get("total_lines_removed")),
    }


def claude_transcript_stats(transcript_path: str) -> Dict[str, Any]:
    """Model, context size and per-turn output from a Claude Code transcript tail.

    The statusLine carries these when the client renders one; the desktop
    entrypoint does not run it, so the transcript is the reliable source.
    """
    if not transcript_path or not os.path.exists(transcript_path):
        return {}
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 256_000))
            lines = fh.read().decode("utf-8", "ignore").splitlines()
    except Exception:
        return {}
    model = ""
    effort = ""
    ctx = 0
    turn_out = 0
    for line in lines:
        try:
            d = json.loads(line)
        except Exception:
            continue
        typ = d.get("type")
        msg = d.get("message") or {}
        if typ == "user":
            # A real prompt starts a new turn; tool results do not.
            content = msg.get("content")
            real = isinstance(content, str) and content.strip() != ""
            if isinstance(content, list):
                real = any(
                    isinstance(b, dict) and b.get("type") != "tool_result"
                    for b in content
                )
            if real:
                turn_out = 0
        elif typ in ("api-request", "api-request-blob"):
            body = d.get("params") if typ == "api-request" else d.get("message")
            if isinstance(body, dict):
                oc = body.get("output_config")
                if isinstance(oc, dict) and oc.get("effort"):
                    effort = str(oc["effort"])
        elif typ == "assistant":
            if msg.get("model"):
                model = str(msg["model"])
            u = msg.get("usage") or {}
            if u:
                ctx = (int(u.get("input_tokens") or 0)
                       + int(u.get("cache_read_input_tokens") or 0)
                       + int(u.get("cache_creation_input_tokens") or 0))
                turn_out += int(u.get("output_tokens") or 0)
    out: Dict[str, Any] = {"tokens_out": turn_out}
    if model:
        out["model"] = model
    if effort:
        out["effort"] = effort
    if ctx:
        out["tokens_in"] = ctx
    return out


def claude_turn_stats(transcript_path: str) -> Dict[str, Any]:
    """Sum usage over one turn from the transcript tail (fallback path)."""
    if not transcript_path or not os.path.exists(transcript_path):
        return {}
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 256_000))
            chunk = fh.read().decode("utf-8", "ignore").splitlines()
    except Exception:
        return {}
    tin = tout = 0
    model = ""
    for line in reversed(chunk):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("type") != "assistant":
            continue
        msg = d.get("message") or {}
        u = msg.get("usage") or {}
        tin += int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
        tout += int(u.get("output_tokens") or 0)
        model = model or msg.get("model") or ""
        if tin and tout:
            break
    return {"tokens_in": tin, "tokens_out": tout, "model": model}


# ---------------------------------------------------------------- Codex
_META_CACHE: Dict[str, str] = {}


def _codex_thread_source(path: str) -> str:
    """session_meta'daki thread_source: user | subagent | guardian_review | ..."""
    if path in _META_CACHE:
        return _META_CACHE[path]
    src = ""
    if path.endswith(".jsonl"):
        try:
            with open(path, "rb") as fh:
                first = fh.readline(200_000)
            d = json.loads(first.decode("utf-8", "ignore"))
            src = str((d.get("payload") or {}).get("thread_source") or "")
        except Exception:
            src = ""
    _META_CACHE[path] = src
    return src


def codex_latest_rollout(prefer_user: bool = True) -> Optional[str]:
    """Newest rollout, preferring the user's own session.

    Codex Desktop also updates guardian/sub-agent files on every turn. Those are
    synthetic sessions such as "codex-auto-review"; the user's session should be
    the one on the display.
    """
    root = os.path.join(CODEX_DIR, "sessions")
    if not os.path.isdir(root):
        return None
    cands = []
    for dirpath, _, files in os.walk(root):
        for fn in files:
            if not fn.endswith((".jsonl", ".jsonl.zst")):
                continue
            p = os.path.join(dirpath, fn)
            try:
                cands.append((os.path.getmtime(p), p))
            except OSError:
                continue
    if not cands:
        return None
    cands.sort(reverse=True)
    if prefer_user:
        for _, p in cands[:25]:
            if _codex_thread_source(p) in ("", "user", "agent_created_thread"):
                return p
    return cands[0][1]


def _tail_rollout(path: str, max_bytes: int = 512_000) -> str:
    if path.endswith(".zst"):
        try:
            raw = subprocess.run(["zstd", "-dc", path], capture_output=True, timeout=6).stdout
            return raw[-max_bytes:].decode("utf-8", "ignore")
        except Exception:
            return ""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            return fh.read().decode("utf-8", "ignore")
    except Exception:
        return ""


def _quota_window(entry, fallback):
    """Map a Codex rate-limit entry to 'session' (5h) or 'week' by its window."""
    if not isinstance(entry, dict):
        return None
    if entry.get("used_percent") is None:
        return None
    wm = entry.get("window_minutes")
    try:
        wm = int(wm) if wm is not None else None
    except Exception:
        wm = None
    if wm is not None:
        if wm <= 360:
            return "session"
        if wm >= 1440:
            return "week"
    return fallback


def codex_stats(path: Optional[str] = None) -> Dict[str, Any]:
    """Newest token_count event: usage + rate limits (5h/weekly windows)."""
    path = path or codex_latest_rollout()
    if not path:
        return {}
    text = _tail_rollout(path)
    if not text:
        return {}
    usage: Dict[str, Any] = {}
    limits: Dict[str, Any] = {}
    model = ""
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("type") == "turn_context":
            model = (d.get("payload") or {}).get("model") or model
        p = d.get("payload") or {}
        if p.get("type") == "token_count":
            info = p.get("info") or {}
            tu = info.get("total_token_usage") or {}
            if tu:
                usage = {
                    "tokens_in": int(tu.get("input_tokens") or 0),
                    "tokens_out": int(tu.get("output_tokens") or 0),
                }
            rl = p.get("rate_limits") or {}
            if rl:
                # Codex reports the window length; do not assume primary = 5h.
                for name, entry in (("session", rl.get("primary")),
                                    ("week", rl.get("secondary"))):
                    win = _quota_window(entry, name)
                    if win:
                        limits[win] = float(entry["used_percent"]) / 100.0
    out: Dict[str, Any] = {"agent": "codex", "model": model}
    out.update(usage)
    if limits:
        out["quota"] = limits
    return out


_CODEX_ALIAS = {
    "exec": "bash", "shell": "bash", "exec_command": "bash",
    "apply_patch": "edit", "read_file": "read", "view_image": "read",
    "web_search": "web", "web_fetch": "web",
}


def _codex_detail(p: Dict[str, Any]) -> str:
    if p.get("type") == "custom_tool_call":
        return re.sub(r"\s+", " ", str(p.get("input") or "")).strip()[:19]
    raw = p.get("arguments")
    args: Any = {}
    if isinstance(raw, str):
        try:
            args = json.loads(raw)
        except Exception:
            args = {}
    elif isinstance(raw, dict):
        args = raw
    if isinstance(args, dict):
        for k in ("command", "cmd", "path", "file_path", "pattern", "query",
                  "url", "prompt", "description"):
            v = args.get(k)
            if isinstance(v, str) and v.strip():
                return re.sub(r"\s+", " ", v.strip())[:19]
        for v in args.values():
            if isinstance(v, str) and v.strip():
                return re.sub(r"\s+", " ", v.strip())[:19]
    return re.sub(r"\s+", " ", str(raw or "")).strip()[:19]


_TURN_CACHE: Dict[str, tuple] = {}


def _codex_turn_context(path: str, max_bytes: int = 4_000_000):
    """(model, effort) from the last turn_context, scanning backwards if needed.

    In long sessions the turn_context at the start of a turn falls outside the
    512 KB tail, so the result is cached once per session.
    """
    if path in _TURN_CACHE:
        return _TURN_CACHE[path]
    if path.endswith(".zst"):
        return ("", "")
    model = effort = ""
    try:
        size = os.path.getsize(path)
        pos, scanned, chunk = size, 0, 1_000_000
        with open(path, "rb") as fh:
            while pos > 0 and scanned < max_bytes and not (model or effort):
                start = max(0, pos - chunk)
                fh.seek(start)
                text = fh.read(pos - start).decode("utf-8", "ignore")
                for line in reversed(text.splitlines()):
                    if '"turn_context"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    p = d.get("payload") or {}
                    if p.get("model"):
                        model = str(p["model"])[:16]
                    if p.get("effort"):
                        effort = str(p["effort"])[:8]
                    if model or effort:
                        break
                scanned += pos - start
                pos = start
    except Exception:
        model = effort = ""
    if model or effort:
        _TURN_CACHE[path] = (model, effort)
    return (model, effort)


def codex_activity(path: Optional[str] = None) -> Dict[str, Any]:
    """Live phase from the rollout tail.

    task_started → THINK · tool call → TOOL · task_complete → DONE.
    Even when Codex's `notify` command belongs to another app (e.g. Computer Use)
    the display keeps working; config.toml is left untouched.
    """
    path = path or codex_latest_rollout()
    if not path:
        return {}
    text = _tail_rollout(path)
    if not text:
        return {}
    out: Dict[str, Any] = {}
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        t = d.get("type")
        p = d.get("payload") or {}
        if not isinstance(p, dict):
            continue
        if t == "turn_context":
            if p.get("model"):
                out["model"] = str(p["model"])[:16]
            if p.get("effort"):
                out["effort"] = str(p["effort"])[:8]
        elif t == "event_msg":
            pt = p.get("type")
            if pt == "task_started":
                out.update(phase="thinking", detail="", subdetail="")
            elif pt == "task_complete":
                out.update(phase="done")
            elif pt in ("turn_aborted", "turn_failed"):
                out.update(phase="idle")
        elif t == "response_item":
            pt = p.get("type")
            if pt in ("function_call", "custom_tool_call"):
                name = str(p.get("name") or "tool").lower()
                out.update(phase="tool", tool=_CODEX_ALIAS.get(name, name)[:10],
                           detail=_codex_detail(p))
            elif pt in ("function_call_output", "custom_tool_call_output"):
                out.update(phase="thinking")
    if out and not (out.get("model") and out.get("effort")):
        m, e = _codex_turn_context(path)
        if m and not out.get("model"):
            out["model"] = m
        if e and not out.get("effort"):
            out["effort"] = e
    return out


def parse_codex_notify(payload: Dict[str, Any]) -> Dict[str, Any]:
    typ = payload.get("type") or ""
    msg = payload.get("last-assistant-message") or payload.get("last_assistant_message") or ""
    out: Dict[str, Any] = {"agent": "codex", "cwd": payload.get("cwd") or ""}
    if typ in ("agent-turn-complete", "turn-complete"):
        out.update(phase="done", detail="", subdetail="")
    elif typ in ("approval-requested", "exec-approval-requested"):
        out.update(phase="approval", detail=msg[:20], subdetail="")
    else:
        out.update(phase="thinking")
    return out
