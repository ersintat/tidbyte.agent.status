# Tidbyt AI agent status

Turn a [Tidbyt](https://tidbyt.com) 64×32 LED display into a live status screen for
your coding agents: what the model is doing, which tool is running, how many tokens
it burned, what it cost, and when it is waiting for your approval.

![All screens](previews/screens.png)

Works with **Claude Code** (hooks), **Codex** (session rollouts) and
**DeepSeek Harness / DSH** (a small host plugin). One machine runs the daemon and
owns the display ("hub"); any number of machines can report to it over the LAN
("client").

## How it works

```
HUB MACHINE                              CLIENT MACHINE(S)

 Claude/Codex/DSH ─► bridge ─┐           Claude/Codex/DSH ─► bridge
                             │                        │
                             ▼      HTTP :7777         │
                          daemon ◄──────────────────────┘
                             │
                             ▼
                    animated WebP ─► Tidbyt
```

- **Agents emit events, the daemon renders pixels.** Each hook does one POST with a
  1 s timeout; your agent never waits on the display.
- **Animation runs on the device.** The daemon sends a short 16-frame WebP and the
  Tidbyt loops it, so there is no need to push once per second.
- **Pushes happen only on state changes** (minimum 4 s apart). The hub shows the
  machine whose event is newest and labels it (`MBA`, `MINI`, …).

## What you get

| State | Screen |
|---|---|
| Idle | `IDLE` face with blinking eyes, or a big clock while nothing runs |
| Thinking | `THINK` with elapsed time, model name and an equalizer |
| Tool running | `TOOL` with a tool icon, scrolling command and spinner |
| Counters | `TOKENS` / `SPLIT` with context bar |
| Turn finished | `DONE` with a drawn check mark |
| Needs approval | `NEEDS OK` pulsing amber frame (interrupts the rotation) |
| Limits / balance | 5 h and weekly quota bars (mapped by the window length each provider reports), or DeepSeek balance. Only recent samples are shown (30 min for the 5 h window, 24 h for the weekly one); a plan without a 5 h window shows a single `7D` bar. |

Agent colours: Claude terracotta, Codex green, DSH violet.

## Requirements

- **Hub:** macOS with `launchd` (that is how the daemon starts at login), Python 3.9+
  and Pillow.
- **Tidbyt** with the original firmware. API token and device ID come from the
  Tidbyt mobile app under **Settings → API**.
- **Client machines:** Python 3 (no extra packages) plus whatever agent you use.
  Claude Code gets hooks; DSH gets the bundled plugin; Codex is read from its
  session files.
- Optional: `zstd` for old compressed Codex sessions (`brew install zstd`).

## Try it without a Tidbyt

The daemon has a preview mode that renders WebP files instead of pushing:

```bash
git clone https://github.com/ersintat/tidbyte.agent.status.git
cd tidbyte.agent.status
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python src/daemon.py --preview &   # listens on :7777
.venv/bin/python simulate.py                 # plays a fake Claude session
ls ~/.tidbyt-agents/previews                 # thinking.webp, tool.webp, ...
```

Render a contact sheet of every screen:

```bash
.venv/bin/python src/render.py --sheet previews/screens.png --scale 6
```

## Install the hub

```bash
bash setup-hub.sh --api-token "<TIDBYT_API_TOKEN>" --device-id "<DEVICE_ID>"
```

The script:

1. checks Python and creates `.venv` with Pillow,
2. runs `doctor.py`,
3. merges the hooks into `~/.claude/settings.json` — **a timestamped backup is
   written first**, existing hooks are kept — and creates
   `~/.tidbyt-agents/config.json` with a random daemon token,
4. installs the `com.tidbyt.agents` LaunchAgent so the daemon starts at login,
5. prints a `handoff.json` block with the LAN address and daemon token.

You can leave the Tidbyt credentials out and add them later; until then the daemon
logs `skip: no api_token/device_id` and pushes nothing. When macOS' firewall asks
whether `python` may accept incoming connections, allow it — otherwise clients
cannot reach the hub.

Verify:

```bash
curl -s http://127.0.0.1:7777/ping             # {"ok": true}
curl -s http://127.0.0.1:7777/state | python3 -m json.tool
tail -5 ~/Library/Logs/tidbyt-agents.log       # [push] ... -> cloud 200
```

## Connect a second machine (client)

Copy this repository to the client, then:

```bash
python3 install.py --role client \
    --hub http://<HUB_LAN_IP>:7777 \
    --token <DAEMON_TOKEN> \
    --label MBA \
    --apply
```

- `--label` is the short name shown on the display (max 10 characters).
- This writes hooks into `~/.claude/settings.json` (backup kept) and
  `~/.tidbyt-agents/client.json`.
- **Do not run the daemon on a client.** Restart Claude Code so it picks up the hooks.

## Codex

No `notify` entry is required. The daemon reads `~/.codex/sessions/**/rollout-*.jsonl`,
skips guardian/sub-agent rollouts, and derives THINK / TOOL / DONE from
`task_started`, tool calls and `task_complete`. Your existing `notify` command (for
example computer-use) is left untouched.

Old Codex CLI sessions compressed as `.jsonl.zst` only report turn completion; for
those you can add the bridge manually:

```toml
# ~/.codex/config.toml
notify = ["/usr/bin/python3", "/path/to/tidbyt-agents/hooks/bridge.py", "codex"]
```

## DeepSeek Harness (DSH)

The `dsh-plugin/` directory is a small Host plugin that forwards tool calls,
thinking, turn end, approval requests and token usage to `/agent/hook`. It reads
`~/.tidbyt-agents/client.json`, so it works on a client with no extra setup and
falls back to `http://127.0.0.1:7777` on the hub.

Install it from the agent (`plugin_manager` → `install_bundle` with the
`dsh-plugin` directory as target) or from the GUI: **Plugins → Add plugin → local
folder**.

## Configuration

`~/.tidbyt-agents/config.json`:

```json
{
  "device": {
    "mode": "cloud",
    "api_token": "…",
    "device_id": "…",
    "ip": "192.168.1.25",
    "port": 31337
  },
  "daemon": { "port": 7777, "bind": "0.0.0.0", "token": "…" },
  "dsh": { "api_key": "", "balance": "" }
}
```

- `device.mode`: `cloud` (recommended) pushes to `api.tidbyt.com`; `local` is an
  experimental LAN push that only works on firmware with the local API enabled.
- `daemon.bind`: `0.0.0.0` lets clients connect; `127.0.0.1` keeps it local.
- `dsh.api_key` / `dsh.balance`: optional DeepSeek balance on the idle LIMITS screen.

## HTTP API

| Endpoint | Purpose |
|---|---|
| `POST /claude/hook`, `/claude/status` | Claude Code hooks and statusLine |
| `POST /codex/notify` | Codex `notify` |
| `POST /agent/hook` | generic event: `{agent, phase, tool, detail, tokens_in, …}` |
| `GET /state`, `/ping` | current slots / health |

Requests carry the daemon token in the `X-Agent-Token` header. Loopback requests
(the hub's own hooks and the DSH plugin) are accepted without it; LAN requests are
rejected with `401` when the token is missing or wrong.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'PIL'` | The service is pointing at a Python without Pillow. Re-run `./service/install-service.sh`; it prefers `.venv/bin/python`. |
| `Pillow` will not install | Your `python3` may be too new for a wheel. Try `PYTHON=/opt/homebrew/bin/python3.13 bash setup-hub.sh`. |
| `cloud 401` | Wrong Tidbyt API token; fetch it again from the app. |
| `skip: no api_token/device_id` | Add the Tidbyt credentials and restart the service. |
| Screen stays on IDLE while Codex works | No rollout written in the last 15 minutes, or only guardian/sub-agent files. Check `~/.codex/sessions`. |
| Client cannot reach the hub | Allow incoming connections for `python` in the macOS firewall; check the LAN IP in `handoff.json`. |
| Port 7777 busy | Change `daemon.port` in the config and reinstall the service. |

## Repository layout

| Path | What it is |
|---|---|
| `src/render.py` | 5×7 bitmap font, all screens, WebP/GIF output |
| `src/daemon.py` | HTTP receiver, state machine, rotation, push loop |
| `src/collect.py` | Claude hook/statusLine and Codex rollout parsers |
| `hooks/bridge.py` | 1 s thin bridge on the agent side |
| `dsh-plugin/` | DeepSeek Harness host plugin |
| `install.py` | hook / statusLine / config installation |
| `setup-hub.sh` | one-command hub install |
| `service/` | launchd plist and installer |
| `simulate.py` | end-to-end test without a device |
| `DESIGN.md` | screen specifications and visual language (Turkish) |

## Limitations

- macOS only for the hub service (launchd). The daemon itself is portable Python,
  but the installer is not.
- 64×32 is small: about 10 characters per line; long paths are shortened and
  commands scroll.
- Cloud pushes have roughly 1–3 s latency; the local API is faster when available.
- Codex support depends on Codex Desktop's rollout format and may break on updates.
- Event data stays on your machines, but the rendered frame is sent to Tidbyt's
  cloud API to reach the device.

## Trademarks and disclaimer

Tidbyt is a trademark of Tidbyt, Inc.; Claude and Claude Code are trademarks of
Anthropic, PBC; Codex and OpenAI are trademarks of OpenAI; DeepSeek is a trademark
of DeepSeek. This project is independent and is **not affiliated with, endorsed by,
or sponsored by** any of them. The names are used only to describe compatibility.

The pixel marks in `src/logos.py` exist only to label which agent is running and
remain the property of their owners. If you redistribute this project, you are
responsible for following those owners' brand guidelines; replace `src/logos.py`
with neutral icons if you prefer.

## License

MIT — see [LICENSE](LICENSE).

