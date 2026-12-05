> Türkçe dokümantasyon. Güncel İngilizce sürüm: [README.md](../README.md)

# Agent Status → Tidbyt

Claude Code ve Codex oturumlarını 64×32 LED ekranda canlı gösteren bir köprü.
Model ne yapıyor, hangi aracı çalıştırıyor, kaç token harcadı, ne kadar tuttu —
hepsi animasyonlu tek ekranda.

```
ANA BİLGİSAYAR (hub)                    İKİNCİ MAKİNE (client)

 Claude/Codex ─► bridge ─┐             Claude/Codex ─► bridge ─┐
                         │                                    │
                         ▼        token'li HTTP :7777          │
                      daemon ◄─────────────────────────────────┘
                         │
                         ▼
                   WebP ─► Tidbyt
```

Her makine kendi oturumunu bildirir; hub son olayı en yeni olan makineyi
gösterir. Ekranda makine etiketi (`MBA`, `MINI`) görünür.

## Neden bu mimari

- **Hook'lar olay üretir, ekran çizmez.** Her araç çağrısında 1 sn timeout'lu
  bir POST gider; Claude Code asla beklemez.
- **Animasyon cihazda döner.** Sunucu 16 karelik kısa bir WebP gönderir, Tidbyt
  onu döngüde oynatır. Böylece saniyede bir push gerekmez (bulut API'si
  saniyede bir push'u sevmez).
- **Push sadece durum değişince** (min. 4 sn arayla). Token sayacı 5 saniyelik
  kuantalarla güncellenir.

## Hızlı başlangıç (cihaz olmadan)

```bash
cd tidbyt-agents
python3 src/daemon.py --preview          # :7777 dinler, WebP üretir
python3 simulate.py                      # sahte bir oturum oynatır
ls state/previews/                       # thinking.webp, tool.webp, ...
```

Tüm ekranları tek karede görmek için:

```bash
python3 src/render.py --sheet previews/sheet.png --scale 6
```

## Paket: tek komutla hub kurulumu

Ana bilgisayara vermek için: `tidbyt-agents-hub.zip` + `AGENT_PROMPT.md`.
Oradaki ajan (veya siz) şunu çalıştırır:

```bash
cd tidbyt-agents
bash setup-hub.sh                # venv + Pillow + hook'lar + launchd servisi + HANDOFF
```

Sonunda `handoff.json` üretir: LAN IP, daemon token'ı, Tidbyt kimliği durumu.
Bu dosyanın içeriği ikinci makinenin client kurulumu için gereken tek şeydir.

## Kurulum — hub + client (elle)

### 1. Ana bilgisayarda (hub)

```bash
python3 doctor.py                          # eksikleri söyler (önce bunu çalıştırın)
python3 install.py --role hub --dry-run    # token ve config'i göster
python3 install.py --role hub --apply
python3 src/daemon.py                      # elle; terminal açık kalmalı
./service/install-service.sh               # ya da launchd servisi (önerilir)
```

`--apply` çıktısında verilen **token** ve **client komutunu** not edin.
Daemon, `config.json` içindeki `device.api_token` + `device.device_id`
doldurulmadan ekrana **hiçbir şey göndermez**.
macOS güvenlik duvarı ilk açılışta "gelen bağlantılara izin ver" diye sorar —
izin verin, yoksa diğer makine bağlanamaz.

### 2. İkinci makinede (client)

```bash
python3 install.py --role client --hub http://<HUB_IP>:7777 \
    --token <HUB_TOKEN> --label MBA --apply
```

Bu komut `~/.claude/settings.json`'a hook'ları yazar ve `~/.tidbyt-agents/client.json`
oluşturur. **Daemon çalıştırılmaz.** Claude Code'u yeniden açın.

Aynı makinede DSH (DeepSeek Harness) kullanılıyorsa `dsh-plugin/` klasörünü de
kurun (aşağıya bakın) — yoksa DSH oturumları ekrana yansımaz.

## DSH (DeepSeek Harness) desteği

`dsh-plugin/` küçük bir Host eklentisidir: araç çağrısı, düşünme, tur sonu,
onay isteği ve token olaylarını `/agent/hook` ucuna yollar. Ajanı bekletmez
(900 ms timeout, hata yutulur) ve `~/.tidbyt-agents/client.json`'ı okur; hub'da
ayar gerekmez, client'ta install.py'nin yazdığı dosyayı kullanır.

```bash
# DSH eklentisi olarak kur (ajan ya da GUI)
#   Plugins › Add plugin › yerel klasör: <proje>/dsh-plugin
# veya ajanın plugin_manager aracıyla: install_bundle target=<proje>/dsh-plugin
```

Ekran rengi ajana göre değişir: Claude terracotta, Codex yeşil, DSH mor.

### 3. Doğrulama

```bash
# hub'da
curl -s http://127.0.0.1:7777/state | python3 -m json.tool
# client'ta
curl -s -X POST http://<HUB_IP>:7777/claude/hook -H "X-Agent-Token: <TOKEN>" \
     -d '{"hook_event_name":"Stop","host":"TEST"}'
# token yoksa 401 dönmeli
```

Codex için `notify` **gerekmez**: daemon `~/.codex/sessions/**` altındaki
kullanıcı oturumunu izler; `task_started`, araç çağrısı ve `task_complete`
olaylarından THINK/TOOL/DONE üretir. Guardian ve alt-ajan rollout'ları atlanır,
`config.toml`'daki mevcut `notify` (ör. computer-use) olduğu gibi kalır.

Yalnızca eski CLI + sıkıştırılmış (`.jsonl.zst`) oturumlarda tur sonu için elle
eklenebilir:

```toml
# ~/.codex/config.toml
notify = ["/usr/bin/python3", "/tam/yol/tidbyt-agents/hooks/bridge.py", "codex"]
```

## Cihaz ayarı

`~/.tidbyt-agents/config.json`:

```json
{
  "device": {
    "mode": "cloud",
    "api_token": "TIDBYT_UYGULAMASINDAN_ALINAN_ANAHTAR",
    "device_id": "CIHAZ_ID",
    "ip": "192.168.1.25",
    "port": 31337
  }
}
```

- **cloud** (önerilen): `POST https://api.tidbyt.com/v0/devices/<id>/push`.
  Token ve device ID, Tidbyt mobil uygulamasında *Settings → API* altında.
- **local** (deneysel): `POST http://<ip>:31337/api/v0/push`. Cihazın LAN API'si
  bazı firmware sürümlerinde kapalı; erişilemezse sessizce cloud'a düşer
  (`mode: "auto"`).

Cihaz testi:

```bash
curl -s http://192.168.1.25:31337/ -o /dev/null -w '%{http_code}\n'
```

## Dosyalar

| Yol | İş |
|---|---|
| `src/render.py` | 5×7 font, 10 ekran, animasyon, WebP/GIF çıktısı |
| `src/collect.py` | Claude hook/statusline/transcript + Codex rollout parser |
| `src/daemon.py` | HTTP alıcı, durum makinesi, döngü, push |
| `hooks/bridge.py` | Ajan tarafındaki 1 sn'lik ince köprü |
| `dsh-plugin/` | DSH Host eklentisi: olayları `/agent/hook`'a yollar |
| `install.py` | Hook/statusline/config kurulumu |
| `simulate.py` | Cihazsız uçtan uca test |

## Uç noktalar

| Yol | İş |
|---|---|
| `POST /claude/hook`, `/claude/status` | Claude Code hook + statusLine |
| `POST /codex/notify` | Codex notify |
| `POST /agent/hook` | jenerik ajan olayı (`{agent, phase, tool, detail, ...}`) |
| `GET /state`, `/ping` | durum / sağlık |

Token `X-Agent-Token` başlığıyla gider. Hub'ın kendi hook'ları ve DSH eklentisi
loopback'ten bağlandığı için token istemez; LAN'dan gelen isteklerde zorunludur.

## Ekranlar

`DESIGN.md` içinde tam spesifikasyon var. Özet:

| Durum | Ekran | Animasyon |
|---|---|---|
| Oturum yok | IDLE | göz kırpma + yanıp sönen imleç |
| Model düşünüyor | THINK | üç fazlı nabız + ekolayzer |
| Araç çalışıyor | TOOL | ikon nabzı, kayan komut, spinner |
| Sayaçlar | TOKENS / SPLIT | büyük sayı + context barı |
| Tur bitti | DONE | çizilen tik işareti |
| İzin bekliyor | NEEDS OK | nabız atan çerçeve |
| Kota | QUOTA | 5 saat / 7 gün barları |

## Sınırlar

- 64×32 = satır başına ~10 karakter (5×7 font, 1 px aralık). Uzun dosya yolları
  kısaltılır, komutlar kayan yazı olur.
- Bulut push gecikmesi ~1–3 sn; yerel API açıksa anında.
- Codex tarafı `~/.codex/sessions/**/rollout-*.jsonl` dosyalarını 5 sn'de bir
  izler; `notify` gerekmez. Eski `.jsonl.zst` oturumları için `zstd` gerekir.
- Orijinal Tidbyt firmware'i varsayılır (Tronbyt/Niblet değil).

## Markalar

Bu proje Tidbyt, Anthropic (Claude), OpenAI (Codex) veya DeepSeek ile bağlantılı
değildir; adlar yalnızca uyumluluğu anlatmak için kullanılmıştır. `src/logos.py`
içindeki piksel logolar sahiplerinin mülkiyetindedir; yeniden dağıtırsanız ilgili
marka kılavuzlarına uymak size aittir.
