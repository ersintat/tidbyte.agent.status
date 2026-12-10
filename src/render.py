#!/usr/bin/env python3
"""64x32 pixel renderer for the Agent Status display.

Everything is drawn on a real 64x32 canvas with a hand-built 5x7 LED font,
so what you see in the previews is exactly what the panel shows.
"""
from __future__ import annotations

import argparse
import math
import time as _time
import os
from dataclasses import dataclass, field
from typing import List

from PIL import Image, ImageDraw

from logos import bits_for

W, H = 64, 32
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- palette
BG     = (6, 7, 10)
WHITE  = (236, 242, 252)
MID    = (150, 162, 186)
DIM    = (74, 84, 104)
FAINT  = (22, 26, 34)
CLAUDE = (217, 119, 87)   # terracotta
CODEX  = (36, 190, 148)   # green
DSH    = (124, 108, 255)  # violet (DeepSeek Harness)
AMBER  = (255, 176, 0)
GREEN  = (74, 222, 128)
RED    = (248, 81, 73)
BLUE   = (96, 165, 250)

# ---------------------------------------------------------------- 5x7 font
_G = {
    " ": ("00000",) * 7,
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "$": ("00100", "01111", "10100", "01110", "00101", "11110", "00100"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ",": ("00000", "00000", "00000", "00000", "01100", "00100", "01000"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    ";": ("00000", "01100", "01100", "00000", "01100", "00100", "01000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "%": ("11001", "11010", "00010", "00100", "01000", "01011", "10011"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    "?": ("01110", "10001", "00001", "00110", "00100", "00000", "00100"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "[": ("01110", "01000", "01000", "01000", "01000", "01000", "01110"),
    "]": ("01110", "00010", "00010", "00010", "00010", "00010", "01110"),
    "#": ("01010", "01010", "11111", "01010", "11111", "01010", "01010"),
    "*": ("00000", "10101", "01110", "11111", "01110", "10101", "00000"),
    "<": ("00010", "00100", "01000", "10000", "01000", "00100", "00010"),
    ">": ("01000", "00100", "00010", "00001", "00010", "00100", "01000"),
    "@": ("01110", "10001", "10111", "10101", "10111", "10000", "01110"),
    "&": ("01100", "10010", "10100", "01000", "10101", "10010", "01101"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
}

GW, GH, GAP = 5, 7, 1


def tw(s: str, scale: int = 1) -> int:
    if not s:
        return 0
    return len(s) * (GW + GAP) * scale - GAP * scale


def text(img, x, y, s, color, scale=1, maxw=None, anchor="l", shadow=None):
    """Draw 5x7 text. anchor: l|r|c. Clips to maxw by dropping characters."""
    s = str(s).upper()
    if maxw is not None:
        while s and tw(s, scale) > maxw:
            s = s[:-1]
        if not s:
            return 0
    w = tw(s, scale)
    if anchor == "r":
        x -= w
    elif anchor == "c":
        x -= w // 2
    d = ImageDraw.Draw(img)
    if shadow:
        for i, ch in enumerate(s):
            g = _G.get(ch, _G["?"])
            gx = x + i * (GW + GAP) * scale
            for ry, row in enumerate(g):
                for rx, v in enumerate(row):
                    if v == "1":
                        d.rectangle((gx + rx * scale + 1, y + ry * scale + 1,
                                     gx + rx * scale + scale, y + ry * scale + scale), fill=shadow)
    for i, ch in enumerate(s):
        g = _G.get(ch, _G["?"])
        gx = x + i * (GW + GAP) * scale
        for ry, row in enumerate(g):
            for rx, v in enumerate(row):
                if v == "1":
                    d.rectangle((gx + rx * scale, y + ry * scale,
                                 gx + rx * scale + scale - 1, y + ry * scale + scale - 1), fill=color)
    return w


def bar(img, box, pct, fg, bg=FAINT):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    d.rectangle(box, fill=bg)
    pct = max(0.0, min(1.0, pct))
    w = int(round((x1 - x0 + 1) * pct))
    if w:
        d.rectangle((x0, y0, x0 + w - 1, y1), fill=fg)


def lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def marquee(s, width, frame, speed=1, gap=4):
    if tw(s) <= width:
        return s
    area = s + " " * gap
    n = len(area)
    off = (frame * speed) % n
    rot = area[off:] + area[:off]
    return rot[: max(1, width // (GW + GAP))]


def fmt_tokens(n):
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        v = n / 1000.0
        return f"{v:.1f}K" if v < 100 else f"{v:.0f}K"
    return f"{n/1_000_000:.2f}M"


def money(s):
    """Cost string, or empty when the client does not report cost."""
    return f"${s.cost_usd:.2f}" if s.cost_usd > 0 else ""


def fmt_secs(s):
    if s < 60:
        return f"0:{s:02d}"
    if s < 3600:
        return f"{s//60}:{s%60:02d}"
    return f"{s//3600}:{(s%3600)//60:02d}"


def short_agent(agent: str) -> str:
    a = (agent or "").lower()
    return {"claude": "CLA", "codex": "COD", "dsh": "DSH", "deepseek": "DSH"}.get(a, a[:3].upper())


_EFFORT = {"minimal": "L", "low": "L", "medium": "M", "high": "H",
           "xhigh": "X", "max": "X", "none": "", "off": ""}


def model_text(s):
    """Model name plus a one-letter reasoning effort, fitted to 10 chars."""
    def shorten(text):
        if "-" in text:
            return text.rsplit("-", 1)[0]
        if " " in text:
            return text.split(" ", 1)[0]
        return text

    base = (s.model or s.agent or "").upper()
    if len(base) > 10:
        base = shorten(base)[:10]
    eff = _EFFORT.get((s.effort or "").lower(), (s.effort or "").upper()[:1])
    if not eff:
        return base[:10]
    full = f"{base} {eff}"
    if len(full) <= 10:
        return full
    return f"{shorten(base)} {eff}"[:10]


def accent(s):
    a = (s.agent or "").lower()
    if a == "codex":
        return CODEX
    if a in ("dsh", "deepseek"):
        return DSH
    return CLAUDE


def blank():
    img = Image.new("RGB", (W, H), BG)
    return img, ImageDraw.Draw(img)


# ---------------------------------------------------------------- icons
def icon_terminal(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.rectangle((x + 1, y + 1, x + 14, y + 14), outline=c)
    d.line((x + 4, y + 4, x + 7, y + 7), fill=c)
    d.line((x + 7, y + 7, x + 4, y + 10), fill=c)
    d.line((x + 9, y + 10, x + 13, y + 10), fill=c)


def icon_pencil(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.polygon([(x + 3, y + 11), (x + 10, y + 2), (x + 13, y + 5), (x + 5, y + 13)], fill=c)
    d.rectangle((x + 2, y + 12, x + 5, y + 14), fill=c)


def icon_doc(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.rectangle((x + 3, y + 1, x + 12, y + 14), outline=c)
    d.line((x + 5, y + 4, x + 10, y + 4), fill=c)
    d.line((x + 5, y + 7, x + 10, y + 7), fill=c)
    d.line((x + 5, y + 10, x + 8, y + 10), fill=c)


def icon_search(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.ellipse((x + 2, y + 1, x + 10, y + 9), outline=c)
    d.line((x + 10, y + 9, x + 14, y + 13), fill=c, width=2)


def icon_globe(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.ellipse((x + 2, y + 1, x + 13, y + 13), outline=c)
    d.line((x + 7, y + 1, x + 7, y + 13), fill=c)
    d.line((x + 3, y + 6, x + 12, y + 6), fill=c)


def icon_robot(img, x, y, c):
    d = ImageDraw.Draw(img)
    d.rectangle((x + 2, y + 5, x + 13, y + 14), outline=c)
    d.rectangle((x + 5, y + 8, x + 6, y + 9), fill=c)
    d.rectangle((x + 9, y + 8, x + 10, y + 9), fill=c)
    d.line((x + 7, y + 1, x + 7, y + 4), fill=c)


ICONS = {
    "bash": icon_terminal, "shell": icon_terminal, "terminal": icon_terminal,
    "edit": icon_pencil, "write": icon_pencil, "multiedit": icon_pencil,
    "read": icon_doc, "grep": icon_search, "glob": icon_search, "ls": icon_search,
    "websearch": icon_globe, "webfetch": icon_globe, "web": icon_globe,
    "task": icon_robot, "agent": icon_robot, "spawn": icon_robot,
}


def icon_for(tool):
    return ICONS.get((tool or "").lower().replace("_", ""), icon_terminal)


def spinner(img, cx, cy, c, phase, r=4):
    d = ImageDraw.Draw(img)
    for i in range(6):
        a = phase * 2 * math.pi - i * math.pi / 3
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.rectangle((round(x) - 1, round(y) - 1, round(x), round(y)), fill=lerp(FAINT, c, (6 - i) / 6))



def draw_logo(img, x, y, agent, color, size=16):
    """Draw the agent logo as a bitmap (sized to be readable on a 64x32 panel)."""
    rows = bits_for(agent, size)
    d = ImageDraw.Draw(img)
    for ry, row in enumerate(rows):
        for rx, ch in enumerate(row):
            if ch == "#":
                d.rectangle((x + rx, y + ry, x + rx, y + ry), fill=color)


# ---------------------------------------------------------------- state
@dataclass
class State:
    agent: str = "claude"
    phase: str = "idle"
    model: str = ""
    effort: str = ""
    project: str = "obsidian"
    tool: str = ""
    detail: str = ""
    subdetail: str = ""
    elapsed: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    context_pct: float = 0.0
    ctx_used: int = 0
    ctx_size: int = 200_000
    turns: int = 0
    files_added: int = 0
    files_removed: int = 0
    quota: dict = field(default_factory=dict)
    tool_count: int = 0
    host: str = ""
    balance: str = ""
    usage5h: int = 0
    usage7d: int = 0



def head(img, st, left, right, lc, rc=DIM, maxleft=6):
    """Header: left label + right value, without collision."""
    left, right = str(left).upper(), str(right).upper()
    if tw(left) + tw(right) + 6 > W:
        left = left[:max(1, (W - tw(right) - 6) // (GW + GAP))]
    text(img, 0, 0, left, lc)
    if right:
        text(img, W, 0, right, rc, anchor="r")


# ---------------------------------------------------------------- screens
def scr_idle(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, s.host or s.agent, "IDLE", c)
    # the logo is breathing: 16x16, centred
    pulse = 0.55 + 0.45 * abs(math.sin(f / n * 2 * math.pi))
    draw_logo(img, (W - 16) // 2, 6, s.agent, lerp(BG, c, pulse))
    text(img, W // 2, 24, "WAITING", MID, anchor="c")
    if (f // 5) % 2 == 0:
        d.rectangle((W - 2, 24, W - 2, 30), fill=c)
    return img


def scr_thinking(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, "THINK", fmt_secs(s.elapsed), c)
    draw_logo(img, 0, 8, s.agent, c, size=16)
    for i in range(3):
        ph = (f / n + i / 3.0) % 1.0
        r = 2 if ph < 0.5 else 1
        cy = 12 - int(2 * math.sin(ph * 2 * math.pi))
        cx = 27 + i * 12
        d.rectangle((cx - r, cy - r, cx + r, cy + r),
                    fill=lerp(FAINT, c, 0.35 + 0.65 * abs(math.sin(ph * math.pi))))
    text(img, W // 2, 24, model_text(s), lerp(MID, BG, 0.15), anchor="c", maxw=62)
    return img


def scr_tool(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, (s.tool or "tool")[:5], fmt_secs(s.elapsed), c)
    pulse = 0.5 + 0.5 * abs(math.sin(f / n * 2 * math.pi))
    icon_for(s.tool)(img, 0, 7, lerp(BG, c, 0.6 + 0.4 * pulse))
    text(img, 18, 8, marquee(s.detail or "working", 46, f), WHITE, maxw=46)
    text(img, 18, 16, marquee(s.subdetail or s.host, 46, f), MID, maxw=46)
    spinner(img, 3, 27, c, f / n, r=3)
    text(img, 10, 24, "RUNNING", lerp(c, BG, 0.1))
    return img


def scr_tokens(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, "TOK", money(s), DIM, c)
    total = s.tokens_in + s.tokens_out
    text(img, W // 2, 8, fmt_tokens(total), WHITE, scale=2, anchor="c", maxw=62)
    if s.context_pct > 0:                     # unknown for some clients
        text(img, 0, 23, f"CTX {int(s.context_pct*100)}%", MID)
        col = GREEN if s.context_pct < 0.6 else AMBER if s.context_pct < 0.85 else RED
        bar(img, (0, 30, W - 1, 31), s.context_pct, col)
    return img


def scr_split(s, f, n):
    """Token breakdown: input vs output, animated counters."""
    img, d = blank()
    c = accent(s)
    head(img, s, "SPLIT", money(s), DIM, c)
    text(img, 0, 8, "IN", DIM)
    text(img, 0, 16, "OUT", DIM)
    text(img, W, 8, fmt_tokens(s.tokens_in), MID, anchor="r")
    text(img, W, 16, fmt_tokens(s.tokens_out), c, anchor="r")
    if s.context_pct > 0:                     # unknown for some clients
        col = GREEN if s.context_pct < 0.6 else AMBER if s.context_pct < 0.85 else RED
        text(img, W // 2, 24, f"CTX {int(s.context_pct*100)}%", lerp(MID, BG, 0.3), anchor="c", maxw=62)
        bar(img, (0, 31, W - 1, 31), s.context_pct, col)
    return img


def scr_done(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, "DONE", fmt_secs(s.elapsed), GREEN, DIM)
    p = min(1.0, (f * 1.7) / n)
    if p > 0.2:
        d.line((4, 15, 13, 22), fill=GREEN, width=3)
    if p > 0.6:
        d.line((13, 22, 30, 8), fill=GREEN, width=3)
    if s.files_added or s.files_removed:
        text(img, W, 9, f"+{s.files_added}", GREEN, anchor="r")
        text(img, W, 17, f"-{s.files_removed}", RED, anchor="r")
    text(img, 0, 25, money(s), MID)
    text(img, W, 25, f"{s.turns}T", MID, anchor="r")
    return img


def scr_approval(s, f, n):
    img, d = blank()
    pulse = 0.35 + 0.65 * abs(math.sin(f / n * 2 * math.pi))
    d.rectangle((0, 0, W - 1, H - 1), outline=lerp((46, 30, 0), AMBER, pulse))
    d.rectangle((28, 3, 34, 15), fill=AMBER)
    d.rectangle((28, 18, 34, 21), fill=AMBER)
    text(img, W // 2, 25, "NEEDS OK", AMBER, anchor="c", maxw=58)
    return img


def scr_quota(s, f, n):
    img, d = blank()
    c = accent(s)
    head(img, s, "QUOTA", s.host or "", DIM)
    rows = []
    if "session" in s.quota:
        rows.append(("5H", s.quota["session"]))
    if "week" in s.quota:
        rows.append(("7D", s.quota["week"]))
    for i, (lab, pct) in enumerate(rows):
        y = 10 + i * 11
        text(img, 0, y, lab, MID)
        # bar in the agent's colour; red past 85% (danger)
        col = c if pct < 0.85 else RED
        bar(img, (13, y, 43, y + 4), pct, col)
        text(img, W, y, f"{int(pct*100)}%", WHITE, anchor="r")
    return img


def scr_error(s, f, n):
    img, d = blank()
    pulse = 0.4 + 0.6 * abs(math.sin(f / n * 2 * math.pi))
    d.rectangle((0, 0, W - 1, H - 1), outline=lerp((40, 8, 8), RED, pulse))
    d.line((24, 6, 31, 19), fill=RED, width=3)
    d.line((31, 19, 40, 6), fill=RED, width=3)
    text(img, W // 2, 25, "ERROR", RED, anchor="c")
    return img


def scr_logo(s, f, n):
    """Idle: the logo ripples (column-based water wave) and bobs."""
    img, d = blank()
    c = accent(s)
    rows = bits_for(s.agent, 32)
    t = f / n

    # 32x32 mask (the logo's native resolution)
    base = Image.new("L", (32, 32), 0)
    bd = ImageDraw.Draw(base)
    for ry, row in enumerate(rows):
        for rx, ch in enumerate(row):
            if ch == "#":
                bd.rectangle((rx, ry, rx, ry), fill=255)

    # shift columns with a sine: a floating, breathing image
    wave = Image.new("L", (32, 32), 0)
    for x in range(32):
        dy = int(round(1.3 * math.sin((x / 32.0) * math.pi * 2 * 1.5 + t * 2 * math.pi * 2)))
        wave.paste(base.crop((x, 0, x + 1, 32)), (x, dy))

    bob = int(round(1.2 * math.sin(t * 2 * math.pi)))
    glow = 0.82 + 0.18 * math.sin(t * 2 * math.pi * 2)
    col = lerp(BG, c, glow)
    img.paste(Image.new("RGB", (32, 32), col), (16, bob), wave)

    # rising bubbles for the whale
    if s.agent in ("dsh", "deepseek"):
        for i, (bx, phase, speed) in enumerate(((11, 0.0, 8), (52, 0.5, 11))):
            y = int((H + 4 - ((t + phase) * speed * 3)) % (H + 6)) - 3
            if 0 <= y < H:
                d.rectangle((bx, y, bx, y), fill=lerp(BG, c, 0.45 + 0.15 * i))
    return img


def scr_limits(s, f, n):
    """5-hour / weekly limits."""
    img, d = blank()
    c = accent(s)
    head(img, s, "LIMITS", short_agent(s.agent), DIM)
    if not s.quota:
        if s.usage7d:
            text(img, 0, 9, "5H", MID)
            text(img, W, 9, fmt_tokens(s.usage5h), WHITE, anchor="r")
            text(img, 0, 19, "7D", MID)
            text(img, W, 19, fmt_tokens(s.usage7d), WHITE, anchor="r")
        elif s.balance:
            text(img, 0, 9, "BALANCE", DIM)
            scale = 2 if len(s.balance) <= 5 else 1
            text(img, W // 2, 16 if scale == 2 else 19, s.balance, WHITE,
                 scale=scale, anchor="c", maxw=62)

        else:
            text(img, W // 2, 12, "NO DATA", MID, anchor="c")
            text(img, W // 2, 22, s.agent, lerp(MID, BG, 0.35), anchor="c")
        return img
    rows = []
    if "session" in s.quota:
        rows.append(("5H", s.quota["session"]))
    if "week" in s.quota:
        rows.append(("7D", s.quota["week"]))
    for i, (lab, pct) in enumerate(rows):
        y = 11 + i * 11
        text(img, 0, y, lab, MID)
        # bar in the agent's colour; red past 85% (danger)
        col = c if pct < 0.85 else RED
        bar(img, (13, y, 43, y + 4), pct, col)
        text(img, W, y, f"{int(pct*100)}%", WHITE, anchor="r")
    return img



def scr_clock(s, f, n):
    """Clock: bold digital time with three logos dancing below."""
    img, d = blank()
    now = _time.localtime()
    tstr = f"{now.tm_hour}:{now.tm_min:02d}"

    # bold clock: draw the same text twice, the second shifted 1 px right
    text(img, W // 2, 0, tstr, WHITE, scale=2, anchor="c", maxw=62)
    text(img, W // 2 + 1, 0, tstr, WHITE, scale=2, anchor="c", maxw=62)

    t = f / n
    for i, agent in enumerate(("claude", "codex", "dsh")):
        phase = i / 3.0
        dy = int(round(2.0 * math.sin((t + phase) * 2 * math.pi)))
        dx = int(round(1.0 * math.sin((t * 1.5 + phase) * 2 * math.pi)))
        x = 7 + i * 19 + dx
        draw_logo(img, x, 17 + dy, agent, accent_for(agent), size=12)
    return img


def accent_for(agent: str):
    a = (agent or "").lower()
    if a == "codex":
        return CODEX
    if a in ("dsh", "deepseek"):
        return DSH
    return CLAUDE



SCREENS = {
    "idle": scr_idle, "thinking": scr_thinking, "tool": scr_tool,
    "writing": scr_tool, "tokens": scr_tokens, "split": scr_split, "done": scr_done,
    "approval": scr_approval, "clock": scr_clock, "error": scr_error, "quota": scr_quota, "limits": scr_limits, "logo": scr_logo,
}


def frame(s, screen=None, f=0, n=16):
    return SCREENS[screen or s.phase](s, f, n)


def frames(s, screen=None, n=16):
    return [frame(s, screen, f, n) for f in range(n)]


# ---------------------------------------------------------------- output
def upscale(im, scale, grid=True):
    big = im.resize((W * scale, H * scale), Image.NEAREST)
    if not grid or scale < 4:
        return big
    px = big.load()
    for y in range(big.height):
        for x in range(big.width):
            if x % scale == 0 or y % scale == 0:
                r, g, b = px[x, y]
                px[x, y] = (int(r * 0.72), int(g * 0.72), int(b * 0.72))
    return big


def save_webp(fr, path, duration_ms=90):
    fr[0].save(path, save_all=True, append_images=fr[1:], duration=duration_ms,
               loop=0, format="WEBP", quality=92, method=4)


def save_gif(fr, path, duration_ms=110, scale=8):
    big = [upscale(im, scale) for im in fr]
    big[0].save(path, save_all=True, append_images=big[1:], duration=duration_ms,
                loop=0, optimize=False)


def save_png(im, path, scale=10):
    upscale(im, scale).save(path)


# ---------------------------------------------------------------- demo
def demo_states():
    base = dict(model="SONNET-5.5", tokens_in=96_400, tokens_out=31_200,
                cost_usd=0.42, context_pct=0.34, ctx_used=68_000, turns=7,
                files_added=142, files_removed=23, elapsed=372,
                quota={"session": 0.41, "week": 0.12})
    return [
        ("IDLE", State(phase="idle", **base)),
        ("THINKING", State(phase="thinking", **base)),
        ("TOOL - BASH", State(phase="tool", tool="bash", detail="build",
                              subdetail="app.tsx", **base)),
        ("TOOL - EDIT", State(phase="tool", tool="edit", detail="screens",
                              subdetail="+42 -7", **base)),
        ("TOKENS", State(phase="tokens", **base)),
        ("SPLIT", State(phase="split", **base)),
        ("DONE", State(phase="done", **base)),
        ("APPROVAL", State(phase="approval", **base)),
        ("QUOTA", State(phase="quota", **base)),
        ("CODEX", State(phase="thinking", agent="codex", model="GPT-6.1",
                        **{k: v for k, v in base.items() if k != "model"})),
    ]


def build_sheet(path, scale=6, cols=3):
    rows = demo_states()
    pad, lab = 14, 18
    cw, ch = W * scale + pad, H * scale + pad + lab
    nrow = math.ceil(len(rows) / cols)
    sheet = Image.new("RGB", (cols * cw + pad, nrow * ch + pad), (14, 14, 16))
    d = ImageDraw.Draw(sheet)
    for i, (name, st) in enumerate(rows):
        cx, cy = pad + (i % cols) * cw, pad + (i // cols) * ch
        sheet.paste(upscale(frame(st, None, 0, 16), scale), (cx, cy + lab))
        d.text((cx, cy + 3), name, fill=(120, 124, 134))
    sheet.save(path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default="")
    ap.add_argument("--each", default="")
    ap.add_argument("--gif", default="")
    ap.add_argument("--webp", default="")
    ap.add_argument("--state", default="")
    ap.add_argument("--scale", type=int, default=8)
    a = ap.parse_args()
    if a.sheet:
        print(build_sheet(a.sheet, a.scale))
        return
    if a.each:
        os.makedirs(a.each, exist_ok=True)
        for name, st in demo_states():
            slug = name.lower().replace(" - ", "-").replace(" ", "-")
            save_png(frame(st, None, 6, 16), os.path.join(a.each, f"{slug}.png"), a.scale)
        print(a.each)
        return
    st = demo_states()[1][1]
    if a.state:
        m = [x for x in demo_states() if x[0].lower().startswith(a.state[:4])]
        st = m[0][1] if m else st
    if a.gif:
        save_gif(frames(st, None, 16), a.gif, scale=a.scale)
        print(a.gif)
    if a.webp:
        save_webp(frames(st, None, 16), a.webp)
        print(a.webp)


if __name__ == "__main__":
    main()
