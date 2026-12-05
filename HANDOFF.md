# HANDOFF — information for the other machine

After installation `handoff.json` is created automatically. Its contents:

```json
{
  "host": "Ersins-Mac-mini",
  "lan_ip": "192.168.1.50",
  "daemon_url": "http://192.168.1.50:7777",
  "daemon_token": "…",
  "hooks_installed": true,
  "tidbyt_device_id": "…",
  "tidbyt_token_set": true,
  "service": "installed",
  "project": "/Users/you/tidbyt-agents"
}
```

| Field | What it is for |
|---|---|
| `lan_ip` | The client on the second machine connects to this address |
| `daemon_token` | The client's `--token` value; a **secret**, do not share it publicly |
| `tidbyt_token_set` | `false` means nothing is being pushed to the display |
| `service` | `installed` means the daemon starts by itself when the Mac boots |
| `hooks_installed` | `false` means the Claude Code hooks were not written |

## Manual verification (optional)

```bash
python3 doctor.py --role hub
curl -s http://127.0.0.1:7777/ping
curl -s http://127.0.0.1:7777/state | python3 -m json.tool | head -20
tail -10 ~/Library/Logs/tidbyt-agents.log
```

Include these outputs too; anything missing shows up here.
