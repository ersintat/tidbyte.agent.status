# Design — agent status on 64×32

## Constraints

- **64 × 32 pixels**, 2048 LEDs. About 10 characters per line (5×7 font + 1 px gap).
- Text must be drawn without anti-aliasing: grey edges between LEDs are unreadable.
  That is why the project uses a hand-drawn 5×7 bitmap font instead of a TTF.
- The device loops a WebP animation → animation lives on the device, pushes happen
  only on state changes.
- Three bands: header `y=0..6`, body `y=7..23`, footer `y=24..31`.

## Visual language

| Element | Value |
|---|---|
| Background | `#06070A` (almost black, close to an unlit LED) |
| Primary text | `#ECF2FC` |
| Claude | `#D97757` (terracotta) |
| Codex | `#24BE94` (green) |
| Warning / approval | `#FFB000` |
| Success | `#4ADE80` |
| Danger | `#F85149` |
| Secondary | `#96A2BA` / `#4A5468` |

Colour identifies the agent: the same screen is terracotta for Claude and green for
Codex.

## Screens

### 1. IDLE — "waiting"
The header shows the machine label (`MBA`, `MINI`) so it is clear which computer is
idle when the hub watches several. The body has two eyes (blinking every 7–8 frames)
and a smile; the footer shows `WAITING` and a blinking cursor. The goal: whoever
glances at the desk sees the screen is alive without it demanding attention.

### 2. THINK — "the model is thinking"
`THINK` plus elapsed time in the header. In the middle, three phase-shifted pulsing
squares; below, the model name with its reasoning effort (`OPUS-5.5 M`, `GPT-6.2 M`,
`DEEPSEEK H`); at the bottom, a 16-bar
equalizer. The equalizer gives a constant "brain working" motion, and watching it is
pleasant as the thinking time grows.

### 3. TOOL — "what it is doing right now"
The most important screen. The header shows the tool name (`BASH`, `EDIT`, `READ`,
`GREP`, `WEB`); on the left a 16×16 icon (terminal, pencil, document, magnifier,
globe); on the right a scrolling command (`npm run build`) and, on the second line,
the target (`app.tsx`, `+42 -7`). At the bottom a spinner + `RUNNING`. The icon
pulses with the tool type.

### 4. TOKENS — "how much have I spent"
A large 2× number (128K), `$0.42` at the top right, `CTX 34%` and a context bar at
the bottom (green up to 60%, amber to 85%, red after that). It is the one screen
meant to be read from a distance, hence the big digits.

### 5. SPLIT — "input/output breakdown"
`IN 96.4K` / `OUT 31.2K` on two lines plus the context bar. Alternates with TOKENS
in a 7/4 second cycle.

### 6. DONE — "turn finished"
A green check is drawn over 8 frames (like a pen stroke), `+142 / -23` line changes
on the right, duration and cost at the bottom. It stays for 8 seconds, then returns
to IDLE.

### 7. NEEDS OK — "waiting for you"
An amber frame pulses, a large `!` in the middle, `NEEDS OK` below. This screen
interrupts the rotation: an approval request must not be missed.

### 8. QUOTA — "quota"
`5H` and `7D` bars. On Codex they come from the `rate_limits` field; on Claude from
the statusline rate-limit field. A sample older than 30 minutes (5 h window) or
24 hours (weekly) is treated as unknown and the screen shows `NO DATA` instead of a
stale percentage.

### 9. ERROR
A red frame and a cross. Not for a broken hook chain, but when a tool reports an
error.

## State machine

```
SessionStart ─► IDLE
UserPromptSubmit ─► THINK
PreToolUse ─► TOOL (tool, detail)
PostToolUse ─► THINK
Notification ─► APPROVAL  (interrupts rotation)
Stop ─► DONE ──8 s──► IDLE
no event for 90 s ─► IDLE
```

`statusLine` refreshes tokens/cost/context every ~300 ms; it never changes the
phase. The active agent is the one that produced an event in the last 90 seconds
(Claude or Codex).

## Rotation

While working, the screen shows the primary screen (THINK/TOOL) for 7 seconds and
statistics (TOKENS/SPLIT) for 4 seconds. IDLE, DONE, APPROVAL and ERROR are not part
of the rotation.

## Data sources

| Data | Source |
|---|---|
| Tool name + parameters | Claude `PreToolUse` hook payload |
| Turn start/end | `UserPromptSubmit`, `Stop` |
| Approval request | `Notification` |
| Tokens, cost, context % | `statusLine` JSON (`cost`, `context_window`) |
| Line changes | `cost.total_lines_added/removed` |
| Codex tokens + quota | `~/.codex/sessions/**/rollout-*.jsonl` → `token_count` |
| Codex turn end | `task_complete` in the rollout (no `notify` needed) |

## Why so few screens

64×32 can tell one thing at a time. Every screen answers one question:
*What is it doing?* (TOOL) · *How long did it take?* (THINK/DONE) · *How much did
it cost?* (TOKENS) · *Is it waiting for me?* (APPROVAL). More than that turns into
a dashboard nobody can read from across the room.
