# HANDOFF — karşı tarafa gönderilecek bilgiler

Kurulumdan sonra `handoff.json` otomatik oluşur. İçeriği:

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
  "project": "/Users/ersins/tidbyt-agents"
}
```

| Alan | Ne işe yarar |
|---|---|
| `lan_ip` | İkinci makinedeki client bu adrese bağlanacak |
| `daemon_token` | Client'ın `--token` değeri; **sır**, herkese açık paylaşma |
| `tidbyt_token_set` | `false` ise ekrana push yapılmıyor demektir |
| `service` | `installed` ise Mac açılınca daemon kendiliğinden başlar |
| `hooks_installed` | `false` ise Claude Code hook'ları yazılmamış |

## Elle doğrulama (isteğe bağlı)

```bash
python3 doctor.py --role hub
curl -s http://127.0.0.1:7777/ping
curl -s http://127.0.0.1:7777/state | python3 -m json.tool | head -20
tail -10 ~/Library/Logs/tidbyt-agents.log
```

Bu çıktıları da ekleyin; eksik ne varsa buradan görülür.
