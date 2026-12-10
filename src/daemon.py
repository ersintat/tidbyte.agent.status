#!/usr/bin/env python3
"""Agent Status daemon: hooks in, 64x32 animations out.

    claude hooks ─┐
    statusline  ─┼─► :7777 ─► state machine ─► render (WebP) ─► Tidbyt
    codex notify ─┘                │
                     rollout poll ─┘

Run:  python3 src/daemon.py            (live, pushes to the device)
      python3 src/daemon.py --preview  (writes WebP/GIF previews only)
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect  # noqa: E402
import render   # noqa: E402

CFG_DIR = os.environ.get("TIDBYT_AGENTS_HOME") or os.path.expanduser("~/.tidbyt-agents")
CFG_PATH = os.path.join(CFG_DIR, "config.json")

DEFAULT_CFG = {
    "device": {
        "ip": "192.168.1.25",
        "port": 31337,
        "mode": "cloud",          # cloud | local | auto
        "api_token": "",
        "device_id": "",
    },
    "daemon": {"port": 7777, "bind": "127.0.0.1", "token": ""},
    "display": {"primary_secs": 7, "stats_secs": 4, "min_push_secs": 4.0,
                "done_hold_secs": 8, "idle_after_secs": 90},
    "preview_dir": os.path.join(CFG_DIR, "previews"),
    "dsh": {"api_key": "", "balance": ""},
}


def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    try:
        with open(CFG_PATH) as fh:
            user = json.load(fh)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except FileNotFoundError:
        pass
    except Exception as exc:
        print(f"[cfg] {CFG_PATH}: {exc}", file=sys.stderr)
    return cfg


# ---------------------------------------------------------------- push
def push_cloud(cfg, webp: bytes) -> str:
    d = cfg["device"]
    if not (d.get("api_token") and d.get("device_id")):
        return "skip: no api_token/device_id"
    url = f"https://api.tidbyt.com/v0/devices/{d['device_id']}/push"
    body = json.dumps({"image": base64.b64encode(webp).decode()}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": f"Bearer {d['api_token']}",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return f"cloud {r.status}"
    except Exception as exc:
        return f"cloud err: {exc}"


def push_local(cfg, webp: bytes) -> str:
    d = cfg["device"]
    base = f"http://{d['ip']}:{d.get('port', 31337)}"
    for path in ("/api/v0/push", "/push", "/"):
        req = urllib.request.Request(base + path, data=webp, method="POST",
                                     headers={"Content-Type": "image/webp"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return f"local {path} {r.status}"
        except Exception:
            continue
    return "local unreachable"


def push(cfg, webp: bytes) -> str:
    mode = cfg["device"].get("mode", "cloud")
    if mode == "local":
        return push_local(cfg, webp)
    if mode == "cloud":
        return push_cloud(cfg, webp)
    local = push_local(cfg, webp)
    return local if local.startswith("local /") or "200" in local else push_cloud(cfg, webp)


# ---------------------------------------------------------------- store
class Slot:
    def __init__(self, agent: str):
        self.agent = agent
        self.state = render.State(agent=agent)
        self.phase_since = time.time()
        self.turn_start = time.time()
        self.last_event = 0.0
        self.tool_count = 0
        self.done_until = 0.0
        self.quota_at = 0.0
        self.lock = threading.Lock()

    def elapsed(self) -> int:
        return max(0, int(time.time() - self.turn_start))

    def apply(self, ev: dict, touch: bool = True):
        with self.lock:
            st = self.state
            now = time.time()
            phase = ev.get("phase")
            if ev.get("reset_turn"):
                self.turn_start = now
                self.tool_count = 0
            if phase:
                if phase == "tool" and ev.get("tool"):
                    self.tool_count += 1
                if phase != st.phase:
                    self.phase_since = now
                if phase == "done":
                    self.done_until = now + 8
                    st.turns += 1
                st.phase = phase
            if ev.get("balance"):
                st.balance = str(ev["balance"])[:8]
            for k in ("tool", "detail", "subdetail", "model", "effort", "project"):
                if ev.get(k):
                    setattr(st, k, ev[k])
            for k in ("tokens_in", "tokens_out", "cost_usd", "context_pct",
                      "ctx_size", "ctx_used", "files_added", "files_removed"):
                if ev.get(k) is not None:
                    setattr(st, k, ev[k])
            if ev.get("usage"):
                st.usage5h = int(ev["usage"].get("h5") or 0)
                st.usage7d = int(ev["usage"].get("d7") or 0)
            if ev.get("quota"):
                st.quota.update(ev["quota"])
                self.quota_at = now
                _save_quota()
                LAST_QUOTA.setdefault(self.agent, {}).update(st.quota)
            if ev.get("host"):
                st.host = str(ev["host"])[:10]
            st.elapsed = self.elapsed()
            st.tool_count = self.tool_count
            if touch and not ev.get("passive"):
                self.last_event = now

    def effective_phase(self) -> str:
        st = self.state
        if st.phase == "done" and time.time() > self.done_until:
            return "idle"
        if st.phase in ("tool", "thinking") and time.time() - self.last_event > 90:
            return "idle"
        return st.phase


SLOTS: dict[str, Slot] = {}
START_TIME = time.time()
BALANCE = {"text": ""}
QUOTA_FILE = os.path.join(CFG_DIR, "quota.json")


QUOTA_TTL = {"session": 30 * 60, "week": 24 * 3600}


def _save_quota():
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        data = {k: {"quota": v.state.quota, "at": v.quota_at}
                for k, v in SLOTS.items() if v.state.quota}
        json.dump(data, open(QUOTA_FILE, "w"))
    except Exception as exc:
        print(f"[quota] write failed: {exc}", file=sys.stderr)


def _fresh_quota(slot) -> dict:
    """Only show quota samples young enough to mean something."""
    if not slot.state.quota:
        return {}
    age = time.time() - slot.quota_at
    out = {}
    for win, ttl in QUOTA_TTL.items():
        if win in slot.state.quota and age <= ttl:
            out[win] = slot.state.quota[win]
    return out


def _load_quota():
    try:
        return json.load(open(QUOTA_FILE))
    except Exception:
        return {}


def refresh_balance(cfg):
    """DeepSeek balance: a manually entered value or an API key lookup."""
    d = cfg.get("dsh") or {}
    manual = str(d.get("balance") or "").strip()
    if manual:
        BALANCE["text"] = manual[:8]
        return
    key = d.get("api_key") or os.environ.get("DEEPSEEK_API_KEY", "")
    if not key:
        return
    try:
        req = urllib.request.Request("https://api.deepseek.com/user/balance",
                                     headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.load(r)
        infos = data.get("balance_infos") or []
        if infos:
            text = str(infos[0].get("total_balance") or "")[:8]
            if text:
                BALANCE["text"] = text
    except Exception as exc:
        print(f"[balance] {exc}", file=sys.stderr)


def slot_for(host: str, agent: str) -> Slot:
    """Each (machine, agent) pair keeps its own state; the hub watches both."""
    key = f"{host}|{agent}"
    slot = SLOTS.get(key)
    if slot is None:
        slot = Slot(agent)
        slot.state.host = host
        SLOTS[key] = slot
        if len(SLOTS) > 16:                      # do not leak memory in a long-lived daemon
            oldest = min(SLOTS, key=lambda k: SLOTS[k].last_event)
            SLOTS.pop(oldest, None)
    return slot


AGENT_DWELL_SECS = 30          # keep one agent on screen at least this long
AGENT_QUIET_SECS = 90          # an agent with no event for this long is idle
DISPLAY_AGENT = {"key": None, "since": 0.0}


def active_slot() -> Slot | None:
    """Newest agent, with a dwell so two busy agents do not flap every event."""
    now = time.time()
    cand = [(s.last_event, k, s) for k, s in SLOTS.items() if s.last_event]
    if not cand:
        DISPLAY_AGENT["key"] = None
        return None
    cand.sort(key=lambda x: x[0], reverse=True)
    newest_key, newest = cand[0][1], cand[0][2]
    key = DISPLAY_AGENT["key"]
    cur = SLOTS.get(key) if key else None
    if cur is not None:
        busy = cur.effective_phase() in ("tool", "writing", "thinking")
        quiet = now - cur.last_event > AGENT_QUIET_SECS
        if busy and not quiet and now - DISPLAY_AGENT["since"] < AGENT_DWELL_SECS:
            return cur
        if busy and not quiet and newest_key == key:
            return cur
    if newest_key != DISPLAY_AGENT["key"]:
        DISPLAY_AGENT["key"] = newest_key
        DISPLAY_AGENT["since"] = now
    return newest


IDLE_LOGO_SECS = 8
CLOCK_SECS = 24
IDLE_LIMITS_SECS = 6
DONE_SECS = 8
DONE_TOKENS_SECS = 6
WORK_SECS = 8
WORK_STATS_SECS = 4
IDLE_ORDER = ("claude", "codex", "dsh")

LAST_AGENT = {"name": "claude"}
LAST_QUOTA: dict = {}


ACTIVE_WINDOW_SECS = 900       # an agent counts as active for 15 minutes


def _agents_in_play() -> list:
    """Only recently active agents get an idle LIMITS screen."""
    now = time.time()
    out = []
    for agent in IDLE_ORDER:
        if any(s.agent == agent and s.last_event and now - s.last_event < ACTIVE_WINDOW_SECS
               for s in SLOTS.values()):
            out.append(agent)
    for slot in SLOTS.values():
        if slot.agent not in out and slot.last_event and now - slot.last_event < ACTIVE_WINDOW_SECS:
            out.append(slot.agent)
    return out


def _has_data(agent: str) -> bool:
    for slot in SLOTS.values():
        if slot.agent == agent:
            st = slot.state
            if _fresh_quota(slot) or st.usage7d:
                return True
            if agent in ("dsh", "deepseek") and (st.balance or BALANCE["text"]):
                return True
    return False


def _idle_plan(dt: float):
    """Idle: clock (the logos dance), then limits/balance in turn."""
    steps = [("claude", "clock", CLOCK_SECS)]
    for agent in _agents_in_play():
        if _has_data(agent):
            steps.append((agent, "limits", IDLE_LIMITS_SECS))
    total = sum(x[2] for x in steps) or 1
    t = dt % total
    for agent, screen, dur in steps:
        if t < dur:
            return screen, agent
        t -= dur
    return steps[-1][1], steps[-1][0]


def _state_for(agent: str):
    # Several machines can run the same agent; show the one that spoke last,
    # otherwise a stale client slot wins over the active local one.
    best = None
    for slot in SLOTS.values():
        if slot.agent == agent and (best is None or slot.last_event > best.last_event):
            best = slot
    if best is not None:
        st = best.state
        q = _fresh_quota(best)
        if q != st.quota:
            st = copy.copy(st)
            st.quota = q
        if agent in ("dsh", "deepseek") and BALANCE["text"]:
            st.balance = BALANCE["text"]
        return st
    st = render.State(agent=agent, phase="idle", model="")
    if agent in ("dsh", "deepseek") and BALANCE["text"]:
        st.balance = BALANCE["text"]
    return st


def pick_screen(slot, cfg):
    """Returns (screen, agent)."""
    now = time.time()
    if slot is None:
        return _idle_plan(now - START_TIME)
    st = slot.state
    phase = st.phase
    if phase in ("approval", "error"):
        return phase, slot.agent

    if phase == "done":
        dt = now - slot.phase_since
        if dt < DONE_SECS:
            return "done", slot.agent
        if dt < DONE_SECS + DONE_TOKENS_SECS:
            return "tokens", slot.agent
        return _idle_plan(dt - DONE_SECS - DONE_TOKENS_SECS)

    if phase in ("tool", "writing", "thinking"):
        idle_for = now - slot.last_event
        if idle_for > 90:
            return _idle_plan(idle_for - 90)
        cycle = (now - slot.phase_since) % (WORK_SECS + WORK_STATS_SECS)
        working = "tool" if phase in ("tool", "writing") else "thinking"
        stats = "split" if working == "tool" else "tokens"
        return (working if cycle < WORK_SECS else stats), slot.agent

    return _idle_plan(now - slot.phase_since)


# ---------------------------------------------------------------- render / push loop
class Display:
    def __init__(self, cfg, preview_only=False):
        self.cfg = cfg
        self.preview_only = preview_only
        self.last_push = 0.0
        self.last_key = ""
        self.last_webp = b""

    def tick(self):
        slot = active_slot()
        cfg = self.cfg
        now = time.time()
        screen, agent = pick_screen(slot, cfg)
        if screen in ("logo", "limits"):
            st = _state_for(agent)
        else:
            LAST_AGENT["name"] = agent
            st = slot.state if slot else _state_for(agent)
            st.elapsed = slot.elapsed() if slot else 0

        minute = time.strftime("%H%M") if screen == "clock" else ""
        key = f"{agent}|{screen}|{minute}|{st.elapsed // 5}|" \
              f"{st.tokens_in}|{st.tokens_out}|{int(st.context_pct*100)}|{st.tool}|{st.detail}"
        # keep idle screens persistent on the device: refresh every 10 s
        keepalive = screen in ("clock", "limits") and (now - self.last_push) >= 10
        if key == self.last_key and not keepalive:
            return
        if now - self.last_push < cfg["display"]["min_push_secs"] and screen != "approval":
            return

        frs = render.frames(st, screen, 16)
        tmp = "/tmp/tidbyt-agents-push.webp"
        render.save_webp(frs, tmp)
        webp = open(tmp, "rb").read()
        if not keepalive and hashlib.sha1(webp).hexdigest() == hashlib.sha1(self.last_webp).hexdigest():
            return

        self.last_key = key
        self.last_webp = webp
        self.last_push = now

        if self.preview_only:
            try:
                os.makedirs(cfg["preview_dir"], exist_ok=True)
                out = os.path.join(cfg["preview_dir"], f"{screen}.webp")
            except OSError:
                out = os.path.join("/tmp", f"tidbyt-preview-{screen}.webp")
            open(out, "wb").write(webp)
            print(f"[preview] {out} ({len(webp)}B) {agent}/{screen}")
            return
        print(f"[push] {agent} {screen} {st.elapsed}s "
              f"${st.cost_usd:.2f} {st.tokens_in + st.tokens_out} tok -> {push(cfg, webp)}")


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    display: Display = None  # type: ignore

    def log_message(self, *a):
        pass

    def _auth(self) -> bool:
        token = (self.display.cfg["daemon"].get("token") or "") if self.display else ""
        if not token:
            return True
        # The hub's own hooks and the DSH plugin connect over loopback: do not
        # make every local command carry the token. LAN requests still need it.
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return True
        return self.headers.get("X-Agent-Token") == token

    def _read(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw.decode("utf-8", "ignore") or "{}")
        except Exception:
            return {}

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/state"):
            out = {}
            for key, v in list(SLOTS.items()):
                with v.lock:                      # POSTs may be writing meanwhile
                    st = dict(v.state.__dict__)
                    st["phase"] = v.effective_phase()
                    st["tool_count"] = v.tool_count
                    st["last_event"] = v.last_event
                out[key] = st
            self._json(200, out)
        elif self.path.startswith("/ping"):
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        p = self.path.rstrip("/")
        payload = self._read()
        if not self._auth():
            print(f"[auth] 401 {self.path} from {self.client_address[0]}", file=sys.stderr, flush=True)
            self._json(401, {"error": "bad token"})
            return
        host = str(payload.get("host") or self.headers.get("X-Agent-Host") or "local")[:10]
        if p in ("/agent/hook",):
            # DSH plugin: the agent name comes in the payload
            agent = str(payload.get("agent") or "dsh")[:8]
            slot_for(host, agent).apply(payload)
        elif p in ("/claude/hook", "/hook"):
            ev = collect.parse_claude_hook(payload)
            ev.update(_claude_transcript_fields(payload))
            slot_for(host, "claude").apply(ev)
        elif p in ("/claude/status", "/status"):
            ev = collect.parse_statusline(payload)
            if not ev.get("model"):
                label = _claude_transcript_fields(payload).get("model")
                if label:
                    ev["model"] = label
            slot_for(host, "claude").apply(ev)
        elif p in ("/codex/notify", "/codex"):
            cslot = slot_for(host, "codex")
            cslot.apply(collect.parse_codex_notify(payload))
            stats = collect.codex_stats()
            if stats:
                cslot.apply(stats)
        else:
            self._json(404, {"error": "unknown endpoint"})
            return
        act = active_slot()
        self._json(200, {"ok": True, "phase": act.effective_phase() if act else "idle", "host": host})

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()


def _claude_transcript_fields(payload) -> dict:
    """Model, context and turn output from the session transcript.

    Hook payloads carry transcript_path; the desktop entrypoint does not run
    statusLine, so this is the only live source for those numbers.
    """
    tp = payload.get("transcript_path") or payload.get("transcriptPath") or ""
    if not tp:
        return {}
    st = collect.claude_transcript_stats(tp) or {}
    out = {}
    if st.get("model"):
        out["model"] = _model_label(st["model"])
    if st.get("effort"):
        out["effort"] = st["effort"]
    if st.get("tokens_in"):
        out["tokens_in"] = st["tokens_in"]
    if "tokens_out" in st:
        out["tokens_out"] = st["tokens_out"]
    return out


def _model_label(raw: str) -> str:
    """'claude-opus-5-5' → 'OPUS-5.5' (fits the 5x7 display)."""
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    if s.startswith("claude-"):
        s = s[len("claude-"):]
    parts = [p for p in s.replace("_", "-").split("-") if p]
    parts = [p for p in parts if not (p.isdigit() and len(p) >= 6)]   # date suffix
    alpha = [p for p in parts if p.isalpha()]
    nums = [p for p in parts if p.isdigit()]
    family = alpha[0] if alpha else (parts[0] if parts else s)
    label = family.upper()
    if nums:
        label += "-" + ".".join(nums[:2])
    return label[:16]


def _hostname() -> str:
    import socket
    try:
        out = os.popen("scutil --get LocalHostName 2>/dev/null").read().strip()
        if out:
            return out.split(".")[0][:10]
    except Exception:
        pass
    return socket.gethostname().split(".")[0][:10]


def codex_watcher(cfg, stop):
    """Poll the newest Codex rollout for live phase, tokens and rate limits.

    Only a session written in the last 15 minutes counts as live; otherwise an
    old rollout would take over the display. Phase information (THINK/TOOL/DONE)
    is read directly from the rollout, so the display works even when Codex's
    `notify` command belongs to another app.
    """
    host = _hostname()
    last_mtime = 0.0
    while not stop.is_set():
        try:
            p = collect.codex_latest_rollout()
            if p:
                mtime = os.path.getmtime(p)
                # only count it live when new data arrives: an idle Codex
                # session should not take over the display
                if mtime > last_mtime and time.time() - mtime < 900:
                    last_mtime = mtime
                    slot = slot_for(host, "codex")
                    slot.state.host = host
                    stats = collect.codex_stats(p)
                    if stats:
                        slot.apply(stats, touch=True)
                    act = collect.codex_activity(p)
                    if act:
                        slot.apply(act, touch=True)
        except Exception as exc:
            print(f"[codex] {exc}", file=sys.stderr)
        stop.wait(5.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="write webp files, never touch the device")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--once", action="store_true", help="render one frame set and exit")
    a = ap.parse_args()

    cfg = load_cfg()
    port = a.port or cfg["daemon"]["port"]
    for key, val in (_load_quota() or {}).items():
        host, _, agent = key.partition("|")
        if isinstance(val, dict) and "quota" in val:
            q = val.get("quota") or {}
            at = float(val.get("at") or 0)
        else:
            q, at = (val if isinstance(val, dict) else {}), 0.0
        if q:
            slot = slot_for(host or "local", agent or "claude")
            slot.state.quota.update(q)
            slot.quota_at = at
    disp = Display(cfg, preview_only=a.preview)
    Handler.display = disp

    if a.once:
        disp.tick()
        return

    stop = threading.Event()
    threading.Thread(target=codex_watcher, args=(cfg, stop), daemon=True).start()

    def balance_loop():
        while not stop.is_set():
            refresh_balance(cfg)
            stop.wait(600)

    threading.Thread(target=balance_loop, daemon=True).start()

    bind = cfg["daemon"].get("bind") or "127.0.0.1"
    srv = ThreadingHTTPServer((bind, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"listening on http://{bind}:{port}  (mode={'preview' if a.preview else cfg['device']['mode']}"
          f"{', token required' if cfg['daemon'].get('token') else ''})")

    try:
        while True:
            disp.tick()
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop.set()
        srv.shutdown()
        print("\nbye")


if __name__ == "__main__":
    main()
