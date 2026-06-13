# Content Service (İçerik Servisi)
## Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Servis Raporu**  
> **Konu:** Multimedya Paylaşımı, Topluluk Değerlendirmeleri ve Konsept Yönetimi

---

## 1. Servisin Rolü ve Değer Önerisi

**Content Service**, Vibe uygulamasının ana içerik üretim ve tüketim merkezidir. Kullanıcıların hazırladıkları tarz videolarını yüklemelerini, topluluğun bu videoları oylamasını ve haftalık tematik moda yarışmalarının (Vibes) yönetilmesini sağlar.

*   **Video Kombin Paylaşımı:** Kullanıcıların MP4 formatındaki kombin videolarını başlık ve etiketlerle paylaşması.
*   **Topluluk Derecelendirmesi (Crowdsourced Rating):** 1-5 yıldız arası topluluk oylamalarıyla kombinlerin objektif olarak puanlanması.
*   **Haftalık Konsept (Vibe) Kurgusu:** "Minimalism", "Retro", "Streetwear" gibi haftalık değişen temalar ve bunlara bağlı post paylaşımları.
*   **Kişiselleştirilmiş Keşfet ve Takip Akışları:** Kullanıcılara özel ana sayfa akışı ve sadece takip ettikleri kişilerin kombinlerini gösteren özel filtreler.

---

## 2. İçerik ve Oylama Akış Diyagramı

Aşağıdaki diyagramda bir kullanıcının yeni bir video yüklemesi ve oylama sürecinin arka uçtaki mikroservis yansımaları gösterilmiştir:

```mermaid
sequenceDiagram
    actor User as Kullanıcı
    participant CS as Content Service
    participant LS as League Service
    participant US as User Service
    
    %% Post Paylaşma
    User->>CS: POST /posts (Video + Vibe ID)
    CS->>CS: Videoyu diskte /uploads altına kaydet
    CS->>US: POST /internal/users/{id}/register-post (Seri ilerlet)
    CS->>US: POST /internal/users/{id}/award (+10 XP)
    CS->>LS: POST /internal/ranked/enter (Lig kuyruğuna sok)
    CS-->>User: 201 Created (Post Detayları)
    
    %% Oylama Süreci
    User->>CS: POST /ratings (Post ID, 1-5 Yıldız)
    CS->>CS: Ortalama Puanı (avg_rating) yeniden hesapla
    CS->>US: POST /internal/users/{owner_id}/notify (Puanlama Bildirimi)
    CS-->>User: 200 OK (Güncel Ortalama Puan)
```

---

## 3. Haftalık Temalar (Vibes) ve Mücadele İlişkisi

Uygulamanın rekabet yapısı haftalık temalar (Vibes) üzerine kuruludur:
*   Yönetici (Admin) her hafta yeni bir "Vibe Prompt" (örneğin "Y2K Grunge", "Clean Minimalist") yayınlar.
*   Kullanıcılar paylaştıkları kombinleri aktif olan bu Vibe ile ilişkilendirir.
*   Moda Mücadeleleri (Battles) sadece aynı Vibe altında paylaşılan kombinler arasında gerçekleşebilir. Bu sayede elmalar elmalarla yarışır; "Streetwear" tarzı bir kombinin "Classic Chic" tarzı bir kombinle adil olmayan şekilde eşleşmesi önlenir.

---

## 4. Medya Depolama ve S3 Entegrasyonu

Moda videoları yüksek disk kapasitesi gerektirdiğinden depolama katmanı soyutlanmıştır:
*   **Yerel Depolama (Geliştirme Ortamı):** Yüklenen videolar konteyner içindeki `/uploads/videos` klasöründe saklanır ve Nginx üzerinden statik dosya olarak servis edilir.
*   **Bulut Depolama Hazırlığı (Canlı Ortam):** Kod mimarisi (`storage.py` soyutlaması) sayesinde, kodda hiçbir değişiklik yapmadan sadece ortam değişkenlerini değiştirerek **AWS S3** veya uyumlu bir MinIO nesne depolama sunucusuna geçiş desteklenmektedir.

---

## 5. Diğer Servisler ile Entegrasyon

Content Service, sistemdeki diğer servisleri şu kritik noktalarda tetikler:
1.  **Kuyruğa Ekleme:** Paylaşılan her genel kombin için anında `league-service` çağrılarak ilgili postun otomatik eşleşme sırasına (ranked queue) girmesi sağlanır.
2.  **Seri & XP Güncelleme:** Paylaşım yapıldığında `user-service` üzerinden kullanıcının günlük post serisi arttırılır ve 10 XP ödülü tanımlanır.
3.  **Kullanıcı Detaylarının Getirilmesi (Hydration):** Post akışı sunulurken, sadece kullanıcı ID'leri değil, isimler ve profil resimleri de `user-service` üzerinden dinamik olarak batch halinde çekilip istemciye sunulur.
