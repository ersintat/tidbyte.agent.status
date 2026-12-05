# Task: Tidbyt Agent Status — hub installation

You are the agent running on the main computer. This repository contains the **hub**
installation of a system that shows Claude Code / Codex sessions on a 64×32 LED
display (Tidbyt). Your goal: finish the installation, bring the device live, and
hand the **HANDOFF** information below to the user.

> If there is a second machine, only a "client" is installed there.
> This machine is the **hub**: the daemon runs here and pushes to the display.

---

## 0. Prerequisites (check, tell the user if anything is missing)

- macOS, a user account (no sudo needed; ask only for `launchctl` if necessary)
- `python3` (3.9+). If missing: `xcode-select --install` or `brew install python`
- Internet (Pillow installation + pushes to `api.tidbyt.com`)

Extract the folder somewhere writable — e.g. `~/tidbyt-agents`.

```bash
cd ~/tidbyt-agents
ls    # you should see setup-hub.sh, install.py, src/, hooks/, service/
```

## 1. Run the installer

```bash
bash setup-hub.sh
```

The script does the following, in order:

1. Verifies the Python version
2. Creates `.venv` and installs **Pillow** into it (does not touch system Python)
3. Runs a health check with `doctor.py --role hub`
4. Runs `install.py --role hub --apply`, which:
   - writes 8 hooks + `statusLine` into `~/.claude/settings.json` (**takes a backup**)
   - creates `~/.tidbyt-agents/config.json` with a random daemon token
5. Installs the `launchd` service (`com.tidbyt.agents`, starts automatically at login)
6. Prints the **HANDOFF** block

If `launchctl` fails with a permission error:

```bash
bash setup-hub.sh --no-service
nohup .venv/bin/python src/daemon.py > /tmp/tidbyt-agents.log 2>&1 &
```

## 2. Add the Tidbyt credentials

Pushing to the display needs the **API token** and **device ID**. Ask the user for
them (Tidbyt mobile app → **Settings → API**). Then:

```bash
bash setup-hub.sh --api-token "TOKEN" --device-id "DEVICE_ID"
# or, if the service is already installed:
./service/install-service.sh
```

Without a token the installation still finishes; the screen simply stays blank
(the log says `skip: no api_token/device_id`). In that case the HANDOFF block shows
`tidbyt_token_set: false` — remind the user.

## 3. Verify

```bash
python3 doctor.py --role hub
curl -s http://127.0.0.1:7777/ping            # {"ok": true}
curl -s http://127.0.0.1:7777/state | head -c 400
tail -5 ~/Library/Logs/tidbyt-agents.log
```

Expected: `ping` → `{"ok": true}`, the log shows `listening on http://0.0.0.0:7777`
and a push attempt. If the first push logs `cloud 200`, the device is live.

## 4. Tell the user

- **Restart Claude Code** (hooks are read at session start).
- **Allow** the connection if the macOS firewall asks (a client will connect).
- The display will show something like `MBA IDLE`; running something in Claude Code
  brings up `THINK` / `BASH`.

## 5. Send the HANDOFF

The installer creates `handoff.json`; give its contents and the `doctor.py` output to
the user. The format is described in `HANDOFF.md`.

---

## Rules

- `~/.claude/settings.json` is **backed up** (`.bak-YYYYmmdd-HHMMSS`); do not delete
  existing hooks or edit the file by hand — the script merges.
- Do not write the token to chat or logs; leave it only in `handoff.json`.
- Do not run `launchctl` commands with `sudo`; they run in the user session.
- Do not force-quit anything (`killall Claude`); ask the user to restart.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `externally-managed-environment` (pip) | The script already uses `.venv`; if `--no-venv` was passed, go back to the venv |
| `Pillow` will not install | `brew install python` and retry; check network/proxy |
| `launchctl bootstrap` error | `--no-service` + `nohup ... &` |
| Port 7777 is busy | Change `daemon.port` in `~/.tidbyt-agents/config.json` and reinstall the service |
| `cloud 401` | Wrong API token; fetch it again from the Tidbyt app |
| `skip: no api_token/device_id` | Do step 2 |
| Nothing on the display but the log is clean | Check the device's Wi-Fi/account; try `curl -s http://<ip>:31337/` |
| Codex tokens never arrive | `brew install zstd` (only needed for old `.jsonl.zst` sessions) |
