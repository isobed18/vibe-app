# AI Service (Kişiselleştirilmiş Yapay Zeka Servisi)
## Teknik Derinlik ve Geliştirici Raporu

---

## 1. Veritabanı Şeması ve Modeller

AI Service, kullanıcı beğenilerini ve gardırop swipe havuzunu `ai.db` SQLite dosyasında saklar.

```mermaid
erDiagram
    SWIPE_ITEMS {
        string id PK
        string name
        string image_url
        string category
        string brand
        string style_tags "JSON String"
        datetime created_at
    }
    SWIPE_ACTIONS {
        string id PK
        string user_id "Referans String"
        string item_id FK
        string action "like | dislike | superlike | save"
        datetime created_at
    }
    SWIPE_ITEMS ||--o{ SWIPE_ACTIONS : "receives"
```

---

## 2. API Endpoints Catalog (Uç Noktalar Kataloğu)

### A. Swipe Modülü
| Metot | Yol | Auth | Açıklama |
| :--- | :--- | :--- | :--- |
| `GET` | `/swipe/feed` | Var | Kullanıcının henüz oylamadığı rastgele veya kategorize swipe kıyafet kartlarını döner. |
| `POST` | `/swipe` | Var | Kıyafet kartı üzerinde yapılan hareketi kaydeder (like, dislike vb.). |
| `GET` | `/swipe/stats` | Var | Kullanıcının toplam beğeni ve hareket istatistiklerini döner. |
| `POST` | `/swipe/seed` | Var (Dev) | Geliştirme ortamında veritabanını test ürünleri ile doldurur. |

### B. Stil ve Öneri Modülü
| Metot | Yol | Auth | Açıklama |
| :--- | :--- | :--- | :--- |
| `GET` | `/ai/style-profile` | Var | Swipe beğenilerinden en çok tekrarlanan marka, etiket ve kategorileri analiz eder. |
| `GET` | `/ai/recommendations` | Var | Kullanıcının stil profiline uyan kıyafet kartlarını Jaccard algoritmasıyla önerir. |

### C. Akıllı Gardırop Modülü (Outfit Transformer Arayüzü)
| Metot | Yol | Auth | Açıklama |
| :--- | :--- | :--- | :--- |
| `GET` | `/ai/wardrobe/recommend` | Var | Kullanıcının kendi gardırobundan CP skoruna göre kombin kombinasyonları üretir. |
| `GET` | `/ai/wardrobe/recommend/complete` | Var | Seçili gardırop öğelerini tamamlayacak en uygun diğer gardırop kıyafetini bulur. |
| `GET` | `/ai/wardrobe/recommend/polyvore` | Var | Gardıroptaki kıyafeti tamamlayacak en iyi ürünü Polyvore kataloğundan (KNN ile) bulur. |
| `GET` | `/ai/wardrobe/fill-slot` | Var | Kombindeki boş bir slota (örneğin ayakkabı) en uyumlu adayları getirir. |
| `POST` | `/ai/wardrobe/score` | Var | Verilen bir kombinin genel uyumluluk (CP) puanını hesaplar. |

### D. Vibe Check (Konsept Doğrulama) Modülü
| Metot | Yol | Auth | Açıklama |
| :--- | :--- | :--- | :--- |
| `POST` | `/ai/vibe-check` | Var | Yüklenen kombin görselini FashionSigLIP ile sınıflandırır, VLM ile raporlar. |
| `POST` | `/ai/video-vibe-check` | Var | Yüklenen kombin videosundan kareler alıp insan-arka plan maskelemesi yapar ve VLM ile oylar. |

---

## 3. Gardırop Önerileri Algoritması ve Vektör Arama

Uygulamanın yapay zeka çıkarımları Sarkar ve ark. (CVPR 2022) mimarisi üzerine kuruludur.
*   **CIR (Complementary Item Retrieval):** Seçilen kıyafetlerin embedding vektörleri ile katalogdaki kıyafetlerin vektörleri arasındaki kosinüs benzerliği (Cosine Similarity) hesaplanır:
    $$\text{Similarity}(u, v) = \frac{u \cdot v}{\|u\| \|v\|}$$
*   **Cinsiyet ve Taksonomi Filtreleme:** Kosinüs benzerliği hesabı yapılmadan önce, kullanıcının cinsiyeti (male/female) ve kombinde halihazırda bulunan kategoriler filtrelenir (örneğin kombinde pantolon varsa, sistem arama uzayından diğer pantolonları eler).
*   **Vektör Arama Ölçeği:** Mevcut katalogda erkekler için 1.806, kadınlar için 5.000 adet 128 boyutlu embedding vektörü bulunmaktadır. Bu ölçekte FAISS veya pgvector gibi vektör veritabanlarına gerek duyulmamış, bellek içi matris çarpımı (`numpy dot-product`) ile milisaniyeler mertebesinde kosinüs araması gerçekleştirilmiştir.

---

## 4. Video Vibe-Check Çıkarım Hattı (Inference Pipeline)

Bir video yüklendiğinde uygulanan veri ön işleme ve çıkarım aşamaları şunlardır:
1.  **Frame Extraction:** OpenCV yardımıyla video dosyasının tam ortasındaki 3 kare deterministik olarak yakalanır.
2.  **Preprocessing (FASHN Masking):** İnsanın arka planla olan görsel ilişkisini kesmek için `segformer_b2_clothes` modeli ile giysi segmentasyonu yapılır. Arka plana yapay Gaussian gürültüsü ($G \sim N(0, \sigma^2)$) eklenir. Bu işlem, modelin sadece kıyafet kesim ve renklerine odaklanmasını sağlar.
3.  **Visual Classification:** İşlenen kareler `FashionSigLIP` görsel omurgasına sahip modelden geçirilerek tarz etiket olasılıkları elde edilir ve 3 kare için ortalaması alınır.
4.  **VLM Evaluation:** Kareler birleştirilerek Ollama API (`qwen2.5vl:7b`) sunucusuna gönderilir. JSON formatında sözel rapor, güç/zayıflık analizi ve 0-100 puanı döndürülür.

---

## 5. Redis Önbellek Stratejisi (Cache-Aside)

Yapay zeka çıkarımlarının oluşturduğu gecikme ve CPU yükünü azaltmak amacıyla Redis önbelleği entegre edilmiştir.
*   **Anahtar Tasarımı:** Önbellek anahtarı (cache key) kullanıcı ID'si, seçilen parça ID'leri ve talep edilen kategori parametrelerinin SHA-256 hash değeri ile oluşturulur: `vibe:ai:rec:<hash>`.
*   **TTL Politikası:** Önbellekteki verilerin ömrü varsayılan olarak 600 saniye (10 dakika) olarak ayarlanmıştır (`RECOMMENDATION_CACHE_TTL`).
*   **Graceful Degradation (Yumuşak Geçiş):** Bağlantı hatalarında `RedisError` yakalanır, hata loglanır ve sistem doğrudan GPU Helper sunucusuna yönlendirilir. Redis kesintisi kullanıcı deneyimini bozmaz.

---

## 6. Circuit Breaker ve Yeniden Deneme Mekanizması (`core/http_client.py`)

GPU Helper sunucusuna yapılan dış çağrılar, dayanıklı bir HTTP istemcisi üzerinden gerçekleştirilir. Ardışık 5 hata alındığında devre 15 saniyeliğine açılır:

```python
class _Circuit:
    def allow(self) -> bool:
        with self.lock:
            if self.opened_at is None:
                return True
            if time.monotonic() - self.opened_at >= OPEN_SECONDS:
                # 15 saniye geçtiyse yarım açık yap, 1 adet test isteği geçir
                self.opened_at = None
                self.failures = FAILURE_THRESHOLD - 1
                return True
            return False
```
Bu tasarım sayesinde, ML sunucusu kapandığında veya çöktüğünde web sunucuları (FastAPI uvicorn worker'ları) kilitlenmez, gelen istekleri fail-fast ile hemen reddederek diğer servislerin (Auth, Post yükleme vb.) çalışmasını korur.
