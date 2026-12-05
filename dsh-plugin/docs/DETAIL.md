# Tidbyt agent display

A bridge that shows DeepSeek Harness sessions on a 64×32 LED display.

## What it does

| DSH event | On the display |
|---|---|
| `tools/pre-execute` | **TOOL** — tool name + short command/file name |
| `tools/post-execute`, `agent/status: running` | **THINK** — pulse + model name |
| `agent/turn-stopping` | **DONE** — 8 s check mark, then IDLE |
| `approval/request`, `user-questions/request` | **NEEDS OK** — amber frame |
| `session/event: assistant/message` | **TOKENS / SPLIT** — per-turn input/output |

Every event is sent to the daemon with `POST /agent/hook` (900 ms timeout, errors
swallowed; the agent never waits). The daemon renders the screen; this plugin does
not talk to the device directly.

## Target address

1. the `config` values of this row (`url`, `token`, `label`, `model`)
2. `TIDBYT_AGENT_URL` / `TIDBYT_TOKEN` / `TIDBYT_LABEL` environment variables
3. `~/.tidbyt-agents/client.json` — written by `install.py` during a client install
4. `http://127.0.0.1:7777` — the hub itself

No extra setup is needed on the hub. On a second machine, after running
`install.py --role client ...`, `client.json` carries the hub address and token.

## Limitations

- Token counts are **per-turn cumulative** input/output, not billed cost. The context
  percentage is not provided by DSH, so the bar stays empty.
- The approval screen is triggered by `approval/request` and `user-questions/request`;
  other blockers appear as DONE/IDLE.
- Tool calls from sub-agents land on the same screen (the display belongs to one
  agent).
