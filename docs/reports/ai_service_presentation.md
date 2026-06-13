# AI Service (Kişiselleştirilmiş Yapay Zeka Servisi)
## Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Servis Raporu**  
> **Konu:** Akıllı Gardırop Önerileri, Stil Analizi ve Video/Görüntü Konsept Doğrulama (Vibe Check)

---

## 1. Servisin Rolü ve Değer Önerisi

**AI Service**, Vibe platformunu sıradan bir sosyal ağdan ayırarak kullanıcılara özel **akıllı stil danışmanı (Digital Stylist)** haline getiren servistir. Kullanıcı davranışlarını analiz eder, kıyafetlerin birbirleriyle ve haftalık konseptlerle uyumluluğunu en son derin öğrenme modelleriyle değerlendirir.

*   **Tinder-Style Moda Keşfi (Swipe Feed):** Kullanıcıların kıyafet kartlarını beğenip geçerek (Like/Dislike) eğlenceli şekilde tarz veri seti oluşturması.
*   **Dinamik Stil Profili:** Kullanıcının geçmiş etkileşimlerinden (Swipe) yola çıkarak beğendiği kumaş, marka, kategori ve stil etiketlerini (tags) analiz etme.
*   **Outfit Transformer Önerileri (Akıllı Gardırop):** 
    *   *Kombin Önerisi:* Kullanıcının kendi gardırobundan en uyumlu parçaları bir araya getirme.
    *   *Kombin Tamamlama (CIR):* Seçilen birkaç parçanın yanına en uygun kıyafeti kendi gardırobundan veya harici **Polyvore** kataloğundan çekip önerme.
*   **Video Vibe Check (Konsept Doğrulama):** Kullanıcının yüklediği kombin videosunu analiz ederek haftalık konsepte (örneğin Streetwear) ne kadar uyduğunu oylayan yapay zeka jürisi.

---

## 2. Yapay Zeka İşlem ve Entegrasyon Döngüsü

Aşağıdaki şemada, ağır GPU hesaplamaları gerektiren çıkarım (inference) süreçlerinin mikroservis mimarisinde nasıl izole edildiği gösterilmiştir:

```mermaid
graph TD
    Client[Mobil Uygulama] -->|1. POST /ai/video-vibe-check| AIService[AI Service :8004]
    
    subgraph AI Servis Katmanı (Hafif Konteyner)
        AIService -->|2. Redis Sorgusu| Redis{Redis Cache}
        Redis -->|Hit: Hazır Sonuç| AIService
        Redis -->|Miss: Yoksa| ProxyCall[Resilient Proxy]
    end

    subgraph GPU Sunucusu (ML Helper Katmanı)
        ProxyCall -->|3. REST API / Circuit Breaker| GPUHelper[ML Backend :8010]
        GPUHelper -->|4a. Video Kare Örnekleme| VideoProcessor[Frame Sampler]
        GPUHelper -->|4b. İnsan/Arka Plan Ayrımı| FASHN[FASHN Human Parser]
        GPUHelper -->|4c. Stil Sınıflandırma| SigLIP[FashionSigLIP Classifier]
        GPUHelper -->|4d. Sözel Değerlendirme| VLM[Ollama / Qwen2.5-VL]
    end

    GPUHelper -->|5. Sonuçları Dön| ProxyCall
    ProxyCall -->|6. Sonucu Redis'e Yaz| Redis
    AIService -->|7. Sonuç Detayları + Grafik Raporu| Client
```

---

## 3. Gardırop Asistanı Modları (Outfit Transformer)

Servis bünyesinde Sarkar ve ark. (CVPR 2022) tarafından geliştirilen **Outfit Transformer** mimarisi entegre edilmiştir. Üç farklı mod sunar:
1.  **Dolaptan Kombin:** Kullanıcının sahip olduğu kıyafetleri bir araya getirerek en yüksek uyumluluk skoruna (CP) sahip kombinleri üretir.
2.  **Dolaptan Tamamla:** Kullanıcı gardırobundan bir parça seçtiğinde (örneğin mavi bir jean), o jeani tamamlayacak en uygun t-shirt veya ayakkabıyı gardırobundan bulur.
3.  **Katalogdan Tamamla:** Seçilen parçaları tamamlayabilecek ürünleri harici 7.000+ ürünlük Polyvore moda kataloğundan arar ve en uyumlu ürün önerilerini görselleştirir.

---

## 4. Video Konsept Doğrulama (Vibe Check) Teknolojisi

Moda mücadelelerine (League Battles) yüklenen kombin videolarının haftalık temalara uygunluğu yapay zeka ile denetlenir:
*   **Video Analizi:** Yüklenen videodan rastgele 3 adet orta kare (middle frames) örneklenir.
*   **Arka Plan Gürültüleme:** Videonun çekildiği oda veya arka planın modeli yanıltmasını önlemek için **FASHN Human Parser** ile insan vücudu maskelenir ve arka plana Gaussian gürültüsü eklenerek sadece kıyafetlerin görsel özelliklerine odaklanılır.
*   **Multimodal VLM Değerlendirmesi:** Kareler birleştirilerek yerel büyük görsel-dil modeline (Qwen2.5-VL) gönderilir. Yapay zeka jürisi kıyafetlerin kesimlerini, renklerini ve dokusunu inceleyerek sözel bir rapor üretir ve 0-100 arası bir puan yansıtır.

---

## 5. Dayanıklılık (Resilience) ve Hata Fallback Kuralları

Yapay zeka çıkarımları pahalı ve hata olasılığı yüksek işlemlerdir:
*   **Circuit Breaker:** ML Yardımcı sunucusu aşırı yüklendiğinde AI Servisi devreyi açarak istekleri hemen reddeder ve uygulamanın donmasını engeller.
*   **Kural Tabanlı Fallback:** Derin öğrenme modeli yanıt vermezse, sistem otomatik olarak kıyafet etiketlerinin Jaccard benzerlik katsayısını hesaplayan hafif bir matematiksel algoritmaya geçer. Kullanıcıya öneri sunulmaya devam edilir, sadece öneri kalitesi hafifçe düşer.
