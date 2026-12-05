# Görev: Tidbyt Agent Status — hub kurulumu

Sen ana bilgisayarda çalışan ajansın. Bu klasör, Claude Code / Codex oturumlarını
64×32 LED ekranda (Tidbyt) gösteren sistemin **hub** kurulumunu içeriyor.
Amacın: kurulumu bitirmek, cihazı canlıya almak ve aşağıdaki **HANDOFF** bilgisini
kullanıcıya vermek.

> İkinci bir makine varsa orada yalnızca "client" kurulur.
> Bu makine **hub**: daemon burada çalışır, ekrana buradan push edilir.

---

## 0. Ön koşullar (kontrol et, eksikse kullanıcıya söyle)

- macOS, kullanıcı hesabı (sudo gerekmez; gerekirse sadece `launchctl` için sor)
- `python3` (3.9+). Yoksa: `xcode-select --install` veya `brew install python`
- İnternet (Pillow kurulumu + `api.tidbyt.com` push için)

Klasörü yazılabilir bir yere çıkar — örn `~/tidbyt-agents`.

```bash
cd ~/tidbyt-agents
ls    # setup-hub.sh, install.py, src/, hooks/, service/ görünmeli
```

## 1. Kurulumu çalıştır

```bash
bash setup-hub.sh
```

Bu script sırayla şunları yapar:

1. Python sürümünü doğrular
2. `.venv` oluşturup içine **Pillow** kurar (sistem python'unu kirletmez)
3. `doctor.py --role hub` ile sağlık kontrolü yapar
4. `install.py --role hub --apply` ile:
   - `~/.claude/settings.json`'a 8 hook + `statusLine` yazar (**yedek alır**)
   - `~/.tidbyt-agents/config.json` üretir, rastgele bir daemon token'ı koyar
5. `launchd` servisi kurar (`com.tidbyt.agents`, açılışta otomatik başlar)
6. Sonunda **HANDOFF** bloğu basar

`launchctl` izin hatası verirse:

```bash
bash setup-hub.sh --no-service
nohup .venv/bin/python src/daemon.py > /tmp/tidbyt-agents.log 2>&1 &
```

## 2. Tidbyt kimliğini ekle

Ekrana push için **API token** ve **device ID** gerekir. Kullanıcıdan iste
(Tidbyt mobil uygulaması → **Settings → API**). Sonra:

```bash
bash setup-hub.sh --api-token "TOKEN" --device-id "CIHAZ_ID"
# ya da servis zaten kuruluysa:
./service/install-service.sh
```

Token yoksa kurulum yine biter; ekran sadece boş kalır (log'da
`skip: no api_token/device_id` yazar). Bu durumda HANDOFF'ta
`tidbyt_token_set: false` olur — kullanıcıya hatırlat.

## 3. Doğrula

```bash
python3 doctor.py --role hub
curl -s http://127.0.0.1:7777/ping            # {"ok": true}
curl -s http://127.0.0.1:7777/state | head -c 400
tail -5 ~/Library/Logs/tidbyt-agents.log
```

Beklenen: `ping` → `{"ok": true}`, log'da `listening on http://0.0.0.0:7777`
ve push denemesi. İlk push'ta `cloud 200` görürsen cihaz canlı demektir.

## 4. Kullanıcıya söyle

- **Claude Code'u kapatıp açsın** (hook'lar oturum başında okunur).
- macOS güvenlik duvarı sorarsa **izin versin** (client bağlanacak).
- Ekranda `MBA IDLE` benzeri bir şey görünecek; Claude Code'da bir şey
  çalıştırınca `THINK` / `BASH` ekranları gelecek.

## 5. HANDOFF'u gönder

`handoff.json` dosyası klasörde oluşur; içeriğini ve `doctor.py` çıktısını
kullanıcıya ver. Format `HANDOFF.md` içinde.

---

## Kurallar

- `~/.claude/settings.json` **yedeklenir** (`.bak-YYYYmmdd-HHMMSS`); mevcut
  hook'ları silme, dosyayı elle düzenleme — script birleştirir.
- Token'ı sohbete/log'a yazma; sadece `handoff.json` içinde bırak.
- `launchctl` komutlarını `sudo` ile çalıştırma; kullanıcı oturumunda çalışır.
- `killall Claude` gibi zorlayıcı işlem yapma; kullanıcıya "yeniden başlat" de.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `externally-managed-environment` (pip) | Script zaten `.venv` kullanır; `--no-venv` verildiyse venv'e dön |
| `Pillow` kurulamadı | `brew install python` sonra tekrar; ağ/proxy kontrolü |
| `launchctl bootstrap` hatası | `--no-service` + `nohup ... &` |
| Port 7777 dolu | `~/.tidbyt-agents/config.json` → `daemon.port` değiştir, servisi yeniden kur |
| `cloud 401` | API token yanlış; Tidbyt uygulamasından yeniden al |
| `skip: no api_token/device_id` | Adım 2'yi yap |
| Ekranda hiçbir şey yok ama log temiz | Cihazın Wi-Fi'ı / hesabı kontrol; `curl -s http://<ip>:31337/` dene |
| Codex token'ları gelmiyor | `brew install zstd` |
