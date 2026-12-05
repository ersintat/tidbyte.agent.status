# Tidbyt agent display

DeepSeek Harness oturumlarını 64×32 LED ekranda gösteren köprü.

## Ne yapar

| DSH olayı | Ekranda |
|---|---|
| `tools/pre-execute` | **TOOL** — araç adı + kısa komut/dosya adı |
| `tools/post-execute`, `agent/status: running` | **THINK** — nabız + model adı |
| `agent/turn-stopping` | **DONE** — 8 sn tik, sonra IDLE |
| `approval/request`, `user-questions/request` | **NEEDS OK** — amber çerçeve |
| `session/event: assistant/message` | **TOKENS / SPLIT** — tur içi girdi/çıktı |

Her olay `POST /agent/hook` ile daemon'a gider (900 ms timeout, hata yutulur;
ajan asla beklemez). Ekran görüntüsünü daemon üretir; bu eklenti cihaza
doğrudan bağlanmaz.

## Hedef adres

1. bu satırın `config` değerleri (`url`, `token`, `label`, `model`)
2. `TIDBYT_AGENT_URL` / `TIDBYT_TOKEN` / `TIDBYT_LABEL` ortam değişkenleri
3. `~/.tidbyt-agents/client.json` — client kurulumunda `install.py` yazar
4. `http://127.0.0.1:7777` — hub'ın kendisi

Hub'da ayrıca ayar gerekmez. İkinci makinede `install.py --role client ...`
çalıştırıldıysa `client.json` oradaki hub adresini ve token'ı taşır.

## Sınırlar

- Token sayısı **tur içi birikimli** girdi/çıktıdır; faturalanmış maliyet değil.
  Context yüzdesi DSH'den gelmediği için bar boş kalır.
- Onay ekranı `approval/request` ve `user-questions/request` ile tetiklenir;
  bunların dışındaki engellemeler DONE/IDLE olarak görünür.
- Alt ajanların araç çağrıları da aynı ekrana düşer (ekran tek ajana aittir).
