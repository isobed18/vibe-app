# Content Service (İçerik Servisi)
## Teknik Derinlik ve Geliştirici Raporu

---

## 1. Veritabanı Şeması ve Modeller

Content Service, paylaşılan kombinleri ve topluluk oylarını `content.db` veritabanında saklar. Veritabanı izolasyon kuralı gereği, `user_id` kolonu `users` tablosuna Foreign Key ile bağlı değildir; sadece düz String olarak tutulur.

```mermaid
erDiagram
    POSTS {
        string id PK
        string user_id "Referans String (FK yok)"
        string vibe_id FK "Vibes tablosuna bağlı"
        string league_id "Referans String (FK yok)"
        string video_url
        string caption
        float avg_rating
        int rating_count
        string visibility "public | league | private"
        datetime created_at
    }
    RATINGS {
        string id PK
        string user_id "Referans String"
        string post_id FK "Posts tablosuna bağlı"
        int score "1..5 arası yıldız"
        datetime created_at
    }
    VIBES {
        string id PK
        string title
        string description
        boolean is_active
        datetime created_at
    }
    POSTS ||--o{ RATINGS : "has"
    VIBES ||--o{ POSTS : "categorizes"
```

---

## 2. API Endpoints Catalog (Uç Noktalar Kataloğu)

| Metot | Yol | Auth | Açıklama | Girdi Türü | Çıktı Şeması |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/vibes` | Var | Tüm aktif ve geçmiş Vibe temalarını listeler. | Query Params | `List[VibeOut]` |
| `GET` | `/vibes/current` | Var | Şu an aktif olan haftalık Vibe temasını döner. | - | `VibeOut` |
| `GET` | `/vibes/{id}` | Var | Belirtilen Vibe detaylarını getirir. | - | `VibeOut` |
| `POST` | `/vibes` | Var (Admin) | Yeni bir Vibe teması oluşturur. | JSON | `VibeOut` |
| `POST` | `/posts` | Var | Yeni bir video kombin yüklemesi yapar. | Multipart Form | `PostOut` |
| `GET` | `/posts/feed` | Var | Ana sayfa akışını döner (`?following=true` ile takip filtresi). | Query Params | `List[PostOut]` |
| `GET` | `/posts/mine` | Var | Giriş yapan kullanıcının kendi kombinlerini listeler. | - | `List[PostOut]` |
| `GET` | `/posts/{id}` | Var | Belirtilen postun detaylarını ortalama puanıyla döner. | - | `PostOut` |
| `PATCH` | `/posts/{id}/visibility` | Var | Postun görünürlüğünü günceller (public/league/private). | Query Params | `PostOut` |
| `DELETE` | `/posts/{id}` | Var | Belirtilen kombini ve ilişkili puanları siler. | - | `StatusOut` |
| `POST` | `/ratings` | Var | Bir kombine 1-5 arası yıldız puanı verir. Ortalama güncellenir. | JSON | `RatingOut` |

---

## 3. Multimedya Yükleme ve Depolama Mimarisi

Kombin videoları Multipart Form veri tipinde alınır. Ağ yükünü ve sunucu hafızasını korumak amacıyla FastAPI `UploadFile` stream arabirimi kullanılır:
*   **Video Boyutu Sınırı:** Nginx düzeyinde `client_max_body_size 200M` olarak yapılandırılmıştır. 200 megabaytı aşan videolar ağ geçidinde (Gateway) doğrudan reddedilir.
*   **Soyutlanmış Depolama Katmanı (`services/storage.py`):**
    ```python
    class BaseStorage:
        def save(self, file_data, path: str) -> str: pass
        def delete(self, path: str): pass
    ```
    Yerel disk depolaması (`LocalStorage`) ve bulut nesne depolaması (`S3Storage`) bu arayüzden türetilmiştir. Ortam değişkenlerinde `AWS_ACCESS_KEY_ID` tanımlandığında sistem otomatik olarak S3 motoruna geçer.

---

## 4. Oylama ve Ortalama Hesaplama Mantığı

Bir kullanıcı `/ratings` endpoint'ine oylama gönderdiğinde süreç şu şekilde işler:
1.  Kullanıcının daha önce bu posta oy verip vermediği kontrol edilir. Varsa eski oy güncellenir, yoksa yeni bir `Rating` satırı eklenir.
2.  Posta ait tüm oyların ortalaması tek bir SQL agregasyonu ile hesaplanır:
    ```sql
    SELECT AVG(score), COUNT(id) FROM ratings WHERE post_id = :post_id
    ```
3.  Elde edilen `avg_rating` ve `rating_count` değerleri performans amacıyla `posts` tablosundaki ilgili satırda denormalize olarak güncellenir. Bu sayede akış (feed) sorgularında her seferinde `JOIN` ve `AVG` maliyeti ödenmez.
4.  Oylama yapan kullanıcı kombin sahibi değilse, `BackgroundTasks` yardımıyla arka planda `user-service` üzerinden kombin sahibine bildirim gönderilir. Bu işlem ana oylama işleminin yanıt süresini (latency) etkilemez.

---

## 5. Servisler Arası İletişim ve Hata Toleransı (`core/services.py`)

Content Service, diğer servislere bağımlıdır ancak bu bağımlılıkların çökmesi durumunda hata vermeyecek şekilde tasarlanmıştır (Graceful Degradation):
*   **Kullanıcı Hydration Başarısızlığı:** `fetch_user_profiles` çağrısı sırasında `user-service` çökerse veya zaman aşımına (3s) uğrarsa, fonksiyon boş bir sözlük (`{}`) döner. Post akışı istemciye hatasız olarak gönderilir, kullanıcı isimleri yerine varsayılan olarak `"Biri"` veya `user_id` yazılır.
*   **Lig Sırasına Ekleme Başarısızlığı:** Kombin paylaşıldıktan sonra `league-service` üzerinden `/internal/ranked/enter` tetiklenirken hata alınırsa, bu durum loglanır ancak kullanıcının kombini başarıyla kaydedilir ve paylaşım işlemi iptal edilmez.
*   **XP Ödülü Kesintisi:** Post paylaşımında XP ödülü gitmezse işlem geri alınmaz (rollback yapılmaz). İlgili hata arka planda loglanır ve daha sonra telafi edilebilir.
