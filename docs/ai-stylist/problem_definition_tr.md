# Vibe AI - Problem Tanımı

> Güncel yön: style compatibility ve outfit compatibility aynı problem değildir.

## Bizim Asıl İki Problemimiz

### 1. Style Compatibility / Vibe Check

Soru:

```text
Bu tam kombin veya görsel, istenen vibe'a uyuyor mu?
```

Örnek:

```text
Bu outfit old_money mi?
Bu outfit streetwear haftasına uygun mu?
```

Pinterest scrape hattımız buna doğal veri üretiyor:

```text
style keyword ile scrape edilen tam görsel -> o style için pozitif aday
```

Bu problem Vibe Check tarafına daha yakın.

### 2. Genel Outfit Compatibility

Soru:

```text
Bu itemlar kendi aralarında uyumlu mu?
```

Bu problem wardrobe tarafına daha yakın. Kullanıcı wardrobe'a temiz item görselleri koyarsa model itemları datasetlerdeki gibi ayrı ayrı görebilir. Polyvore, MCN, NGNN, OutfitTransformer, VICTOR gibi çalışmalar daha çok bu soruna yakındır.

## Item By Item mı, Whole Outfit mi?

Bu kritik ayrım.

### Whole Outfit

Kullanıcı tek fit-check fotoğrafı verir. Model full image üzerinden karar verir.

Artıları:
- Vibe Check ürün deneyimine direkt uyar.
- Segmentation hatalarıyla uğraşmadan hızlı baseline verir.

Eksileri:
- Model bazen kişi, poz, mekan veya fotoğraf estetiğini style sanabilir.
- Hangi item uyuyor/uyumsuz açıklaması zayıf kalır.

### Item By Item

Kombindeki itemlar ayrı ayrı verilir veya segmentation ile ayrılır.

Artıları:
- Outfit compatibility için daha temiz sinyal.
- Wardrobe önerisi için iyi çalışır.
- Hangi item problemi bozuyor sorusu cevaplanabilir.

Eksileri:
- Fit-check fotoğrafından otomatik crop çıkarınca üst üste binme, eksik parça, kötü box/mask problemi olur.
- Polyvore gibi temiz item datasetleri ile gerçek kullanıcı fotoğrafı arasında domain gap oluşur.

## En Mantıklı Ayrım

Vibe App için iki sistemi ayırmak daha sağlıklı:

1. **Vibe Check / weekly challenge**
   - Öncelik: style compatibility.
   - Input: tam outfit fotoğrafı.
   - Model: whole-image style-aware model + VLM açıklama/judge yardımı.

2. **Wardrobe**
   - Öncelik: outfit compatibility ve user preference.
   - Input: temiz item görselleri.
   - Model: item-item compatibility, tamamlayıcı item retrieval, kullanıcı zevki.

## VLM Tamamen Yeterli mi?

VLM'i tamamen ana AI sistemi yapmak mümkün ama riskli.

VLM iyi:
- açıklama üretir,
- vibe önerir,
- 100 üzerinden style score verebilir,
- insan review yükünü azaltır,
- hard negative ve relabel adaylarını bulur.

VLM riskli:
- latency yüksek,
- maliyet/VRAM tüketimi yüksek,
- JSON bazen bozulabilir,
- küçük modeller bazen crash eder,
- skor kalibrasyonu tutarsız olabilir,
- production ranking için pahalıdır.

Bu yüzden öneri:

```text
VLM = teacher / reviewer / explanation engine
küçük trained model = production scorer
```

## Şimdiki Eğitim Yolu

İki paralel view çalıştırılmalı:

### View A - Tam Görsel Style Fit

```text
Pinterest old_money görseli -> old_money uyumlu
aynı görsel + başka vibe -> uyumsuz
```

### View B - Item Set Style Fit

```text
Pinterest old_money görseli -> itemları çıkar
bu itemlar beraber -> old_money uyumlu
aynı item set + başka vibe -> uyumsuz
```

View B şu an VLM item extraction ile başlar. Sonra segmentation/crop eklenir.

## Cevaplar

### Style compatibility ve genel outfit compatibility ayrılmalı mı?

Evet. Vibe Check ve Wardrobe farklı ürün problemleri. Aynı backbone kullanılabilir ama head/task ayrılmalı.

### Outfit compatibility için hazır modelleri kullanmak mantıklı mı?

Evet, özellikle Wardrobe için. MCN, NGNN, OutfitTransformer, VICTOR gibi modeller temiz item setleriyle daha anlamlıdır. Fit-check full photo için direkt yeterli değiller.

### Uyumluluk eğitimindeki kaygıları nasıl çözeriz?

- Full image style-fit baseline kurulur.
- VLM description + item extraction ile semantic sinyal eklenir.
- Segmentation ile item crop çıkarılır.
- Hard negative mining yapılır.
- Outfit compatibility ve style compatibility ayrı head/task olarak eğitilir.
- Wardrobe tarafında temiz item görselleriyle item-item model kullanılır.
- Vibe Check tarafında full-image + item-set style-fit skorları birleştirilir.

