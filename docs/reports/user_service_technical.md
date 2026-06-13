# User Service (Kullanıcı & Kimlik Servisi)
## Teknik Derinlik ve Geliştirici Raporu

---

## 1. Veritabanı Şeması ve Modeller

User Service, ilişkisel veri yapısını `user.db` SQLite dosyasında saklar. Modeller ve alanları aşağıda detaylandırılmıştır.

```mermaid
erDiagram
    USERS {
        string id PK
        string username
        string email
        string password_hash
        string avatar_url
        string bio
        string gender
        int total_points
        boolean is_admin
        int xp
        int level
        string rank_tier
        int rank_points
        int followers_count
        int following_count
        string push_token
        int current_streak
        int longest_streak
        date last_active_date
        int post_streak
        int longest_post_streak
        date last_post_date
        string streak_week_key
        string streak_week_mask
        int streak_saves_used
        int battle_streak
        int longest_battle_streak
        date last_battle_date
        int posts_count
        int battle_wins
        int weekly_battle_wins
        datetime last_ranked_at
    }
    USER_FOLLOWS {
        string id PK
        string follower_id FK
        string following_id FK
        datetime created_at
    }
    NOTIFICATIONS {
        string id PK
        string user_id FK
        string type
        string title
        string body
        string related_id
        boolean is_read
        datetime created_at
    }
    USERS ||--o{ USER_FOLLOWS : "follows / followed by"
    USERS ||--o{ NOTIFICATIONS : "receives"
```

### A. SQLite Migrasyonları (`user_svc/database.py`)
Üretim ortamlarında Alembic kullanılması planlanmakla birlikte, hızlı iterasyonlar için idempotent (tekrar çalışabilir) bir yerel migrasyon mekanizması kurulmuştur:
```python
def _apply_migrations():
    _MIGRATIONS = [
        ("users", "push_token", "VARCHAR(500)"),
        ("users", "current_streak", "INTEGER DEFAULT 0"),
        # ...
    ]
    # Sütun yoksa ALTER TABLE çalıştırılır, varsa sessizce geçilir.
```

---

## 2. API Endpoints Catalog (Uç Noktalar Kataloğu)

### Dışa Açık Endpoint'ler (Gateway Yetkilendirmeli)

| Metot | Yol | Auth | Açıklama | Girdi Şeması | Çıktı Şeması |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Yok | Yeni kullanıcı kaydeder, şifreyi bcrypt'ler. | `UserRegister` | `TokenOut` |
| `POST` | `/auth/login` | Yok | Kullanıcı girişi yapar, JWT token döner. | `UserLogin` | `TokenOut` |
| `GET` | `/auth/me` | Var | Giriş yapan kullanıcının temel profilini döner. | - | `UserOut` |
| `PATCH` | `/auth/me` | Var | Kullanıcı biyografisini ve avatar URL'sini günceller. | `UserUpdate` | `UserOut` |
| `GET` | `/users/me` | Var | Tüm XP, seviye, rütbe ve takipçi sayılarını döner. | - | `UserDetailOut` |
| `GET` | `/users/me/xp` | Var | Seviye atlamak için gereken güncel XP ilerlemesini döner. | - | `UserXPOut` |
| `GET` | `/users/{id}/profile` | Var | Belirtilen kullanıcının profil detaylarını ve takip durumunu döner. | - | `UserProfileOut` |
| `POST` | `/follows/{user_id}` | Var | Belirtilen kullanıcıyı takip etmeye başlar. Takip sayılarını günceller. | - | `FollowStatusOut` |
| `DELETE` | `/follows/{user_id}` | Var | Takibi bırakır. Takip sayılarını azaltır. | - | `FollowStatusOut` |
| `GET` | `/notifications` | Var | Kullanıcının bildirimlerini listeler (`?unread_only=true` desteği). | - | `List[NotificationOut]` |
| `PATCH` | `/notifications/{id}/read` | Var | Belirtilen bildirimi okundu olarak işaretler. | - | `NotificationOut` |
| `PATCH` | `/notifications/read-all` | Var | Tüm bildirimleri okundu yapar. | - | `StatusOut` |

### İç Servis Uç Noktaları (Docker Ağı, Gateway Tarafından Engellenir)

| Metot | Yol | Açıklama | Parametre / Gövde | Çıktı |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/internal/users` | Çoklu kullanıcı adı/profil hydration. | `?ids=id1,id2` | `Dict[id, UserMinOut]` |
| `POST` | `/internal/users/{id}/award` | XP ve RP ödüllendirme tetiklemesi. | `{"xp": int, "rp": int, "reason": str}` | `UserXPOut` |
| `POST` | `/internal/users/{id}/notify` | İç servisler üzerinden bildirim tetikleme. | `{"type": str, "title": str, "body": str, "send_push": bool}` | `StatusOut` |
| `POST` | `/internal/users/{id}/register-post` | Günlük post paylaşım serisini işler. | - | `StreakStatus` |
| `POST` | `/internal/users/{id}/register-battle` | Günlük mücadele katılım serisini işler. | - | `StreakStatus` |

---

## 3. WebSocket Bildirim Altyapısı (`websocket.py`)

Kullanıcılara anlık bildirim göndermek amacıyla Starlette tabanlı WebSocket bağlantıları kullanılır.

*   **Endpoint:** `WS /ws/notifications?token=<JWT>`
*   **Bağlantı Yönetimi (`UserConnectionManager`):** Kullanıcı ID'si ile aktif WebSocket soketini eşleyen bir bellek içi sözlük (`self.connections`) barındırır. Aynı kullanıcı tekrar bağlandığında, eski bağlantı kapatılarak kaynak sızıntısı önlenir.
*   **Thread-Safe Push Sorunu ve Çözümü:** FastAPI istekleri genellikle senkron çalışma iş parçacıklarında (Worker Threads) yürütülürken, WebSocket'ler asenkron olay döngüsünde (Event Loop) çalışır. Senkron veritabanı işlemlerinden asenkron sokete güvenli bir şekilde mesaj gönderebilmek amacıyla `asyncio.run_coroutine_threadsafe` kullanılmıştır:

```python
def push_notification_threadsafe(user_id: str, payload: dict) -> None:
    loop = _main_loop  # ASGI sunucusunun başlangıçta yakalanan olay döngüsü
    if loop is None or not manager.is_connected(user_id):
        return
    message = {"type": "notification", "data": payload}
    asyncio.run_coroutine_threadsafe(manager.push(user_id, message), loop)
```

---

## 4. Expo Push API Entegrasyonu

Mobil uygulamanın arka planda olduğu durumlarda, önemli mücadele eşleşmeleri ve sonuçları Expo Push Notification ağ geçidi üzerinden anlık iletilir:
*   Kullanıcı cihazının ürettiği `ExponentPushToken[...]` değeri `User` tablosundaki `push_token` kolonunda saklanır.
*   `/internal/users/{id}/notify` çağrıldığında ve `send_push=True` olduğunda, HTTP istemcisi aracılığıyla Expo'nun sunucularına (`https://exp.host/--/api/v2/push/send`) asenkron bir POST isteği gönderilir.
*   **Hata Toleransı:** Ağ kesintileri veya geçersiz push token'lar ana işlemin (örneğin mücadele sonuçlandırılmasının) hata verip geri alınmasına (rollback) sebep olmaması için try-except bloğuyla yalıtılmıştır.

---

## 5. Metrikler ve Prometheus Entegrasyonu

Her istek alındığında `setup_metrics` aracılığıyla kaydedilen `MetricsMiddleware` devreye girer.
*   Giriş yapan kullanıcıların istatistiksel dağılımı için `/metrics` uç noktası `prometheus_client` kütüphanesi ile beslenir.
*   Kullanıcı şifre doğrulama işlemlerinde `bcrypt` kütüphanesi CPU yoğun çalıştığından, `/auth/login` ve `/auth/register` isteklerinin gecikme süreleri (`vibe_http_request_duration_seconds`) histogram metriklerinde ayrı kovalarla (bucket) izlenmektedir.
