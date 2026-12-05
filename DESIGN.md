# Tasarım — 64×32'de ajan durumu

## Kısıtlar

- **64 × 32 piksel**, 2048 LED. Satır başına 10 karakter (5×7 font + 1 px aralık).
- Metin anti-aliasing'siz olmalı: LED'ler arası boşlukta gri hale okunmuyor.
  Bu yüzden TTF yerine elle çizilmiş 5×7 bitmap font kullanılıyor.
- Cihaz WebP animasyonu döngüde oynatır → animasyon bizde, push sadece durum
  değişiminde.
- Üç bant: başlık `y=0..6`, gövde `y=7..23`, alt bilgi `y=24..31`.

## Görsel dil

| Öğe | Değer |
|---|---|
| Zemin | `#06070A` (neredeyse siyah, LED'lerin sönük haline yakın) |
| Birincil metin | `#ECF2FC` |
| Claude | `#D97757` (terracotta) |
| Codex | `#24BE94` (yeşil) |
| Uyarı / onay | `#FFB000` |
| Başarı | `#4ADE80` |
| Tehlike | `#F85149` |
| İkincil | `#96A2BA` / `#4A5468` |

Renk kodlaması ajanı anlatır: aynı ekran Claude'da terracotta, Codex'te yeşil.

## Ekranlar

### 1. IDLE — "bekliyorum"
Başlıkta makine etiketi (`MBA`, `MINI`) — hub birden çok makineyi izlediğinde
hangi bilgisayarın boşta olduğu görünsün diye.
Gövdede iki göz (7–8 karede bir kırpar) ve gülümseme çizgisi; altta `WAITING`
ve yanıp sönen imleç. Amaç: masaüstünde bakan kişi ekranın canlı olduğunu
anlasın, ama dikkat çekmesin.

### 2. THINK — "model düşünüyor"
Başlık `THINK` + geçen süre. Ortada fazı kaydırılmış üç kare nabız, altında
model adı (`SONNET-5.5`, `GPT-6.1`), en altta 16 çubuklu ekolayzer. Ekolayzer
"beyin çalışıyor" hissi veren sürekli bir hareket; düşünme süresi uzadıkça
izlemesi keyifli.

### 3. TOOL — "şu an ne yapıyor"
En önemli ekran. Başlıkta araç adı (`BASH`, `EDIT`, `READ`, `GREP`, `WEB`),
solda 16×16 ikon (terminal, kalem, belge, büyüteç, küre), sağda kayan komut
(`npm run build`) ve ikinci satırda hedef (`app.tsx`, `+42 -7`). Altta spinner +
`RUNNING`. İkon, araç tipine göre nabız atar.

### 4. TOKENS — "ne kadar harcadım"
2× ölçekte büyük sayı (128K), sağ üstte `$0.42`, altta `CTX 34%` ve context
barı (60%'a kadar yeşil, 85%'e kadar amber, sonrası kırmızı). Uzaktan okunacak
tek ekran; bu yüzden rakam büyük.

### 5. SPLIT — "girdi/çıktı dökümü"
`IN 96.4K` / `OUT 31.2K` iki satır + context barı. TOKENS ile 7/4 saniyelik
döngüde dönüşümlü gösterilir.

### 6. DONE — "tur bitti"
Yeşil tik 8 karede çizilir (kalem vuruşu gibi), sağda `+142 / -23` satır
değişimi, altta süre ve maliyet. 8 saniye kalır, sonra IDLE.

### 7. NEEDS OK — "seni bekliyor"
Amber çerçeve nabız atar, ortada büyük `!`, altta `NEEDS OK`. Bu ekran
rotasyonu keser: izin isteği kaçırılmamalı.

### 8. QUOTA — "kota"
`5H` ve `7D` barları. Codex `rate_limits` alanından, Claude'da statusline
rate-limit alanından gelir.

### 9. ERROR
Kırmızı çerçeve + çarpı. Hook zinciri koptuğunda değil, araç hatası bildirildiğinde.

## Durum makinesi

```
SessionStart ─► IDLE
UserPromptSubmit ─► THINK
PreToolUse ─► TOOL (araç, detay)
PostToolUse ─► THINK
Notification ─► APPROVAL  (rotasyonu keser)
Stop ─► DONE ──8 sn──► IDLE
90 sn olay yok ─► IDLE
```

`statusLine` her ~300 ms'de token/maliyet/context günceller; fazı değiştirmez.
Aktif ajan = son 90 saniyede olay üreten ajan (Claude veya Codex).

## Rotasyon

Çalışırken ekran 7 sn birincil (THINK/TOOL), 4 sn istatistik (TOKENS/SPLIT)
gösterir. IDLE, DONE, APPROVAL ve ERROR rotasyona girmez.

## Veri kaynakları

| Veri | Kaynak |
|---|---|
| Araç adı + parametre | Claude `PreToolUse` hook payload'ı |
| Tur başlangıcı/bitişi | `UserPromptSubmit`, `Stop` |
| İzin isteği | `Notification` |
| Token, maliyet, context % | `statusLine` JSON (`cost`, `context_window`) |
| Satır değişimi | `cost.total_lines_added/removed` |
| Codex token + kota | `~/.codex/sessions/**/rollout-*.jsonl.zst` → `token_count` |
| Codex tur sonu | `config.toml` → `notify` |

## Neden bu kadar az ekran

64×32'de aynı anda tek şey anlatılır. Her ekran tek bir soruyu yanıtlar:
*Ne yapıyor?* (TOOL) · *Ne kadar sürdü?* (THINK/DONE) · *Ne kadar tuttu?*
(TOKENS) · *Bekliyor mu?* (APPROVAL). Daha fazlası, uzaktan okunamayan
bir panoya dönüşür.
