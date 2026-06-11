# User Service (Kullanıcı & Kimlik Servisi)
## Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Servis Raporu**  
> **Konu:** Kimlik Yönetimi, Sosyal Grafik ve Oyunlaştırma Motoru

---

## 1. Servisin Rolü ve Değer Önerisi

**User Service**, Vibe platformunun temel direğidir. Kullanıcı kimliklerini korur, sosyal ilişkileri (takipçi grafiğini) yönetir ve uygulamanın en kritik özelliklerinden biri olan **oyunlaştırma (gamification)** mekanizmalarını yürütür.

*   **Güvenli Kimlik Yönetimi:** bcrypt algoritması ile şifreleme ve JWT (JSON Web Token) tabanlı oturum yönetimi.
*   **Sosyal İlişki Ağı (Social Graph):** Kullanıcıların birbirlerini takip etmesi ve takipçi sayıları.
*   **Oyunlaştırma ve Katılım Motoru:** XP (Deneyim Puanı), Seviye, Lig Puanı (RP) ve rütbe katmanları.
*   **Gelişmiş Seriler (Streaks):** Kullanıcıların günlük uygulamayı açma, paylaşım yapma ve mücadeleye katılma serilerini takip eden mekanizma.
*   **Gerçek Zamanlı Bildirimler:** WebSockets üzerinden anlık bildirim akışı ve Expo Push API entegrasyonu ile mobil cihazlara anlık bildirimler.

---

## 2. İşlevsel Akışlar (Use Cases)

```mermaid
sequenceDiagram
    actor Client as Mobil Uygulama
    participant Nginx as Gateway
    participant US as User Service
    participant DB as user.db
    
    %% Kayıt Akışı
    rect rgb(220, 230, 242)
        Note over Client, DB: Kullanıcı Kayıt Akışı
        Client->>Nginx: POST /auth/register {username, email, password}
        Nginx->>US: Yönlendir (Port 8001)
        US->>US: Şifreyi bcrypt ile hash'le
        US->>DB: Yeni User satırı oluştur (SQL)
        DB-->>US: Kayıt başarılı
        US->>US: JWT Token üret (SECRET_KEY ile imzala)
        US-->>Client: 201 Created (Token + Kullanıcı Bilgisi)
    end
    
    %% XP Ödüllendirme Akışı
    rect rgb(235, 241, 222)
        Note over Client, DB: İç Servis XP Tanımlama Akışı
        Nginx->>US: (Engellendi!) Dışarıdan internal erişim kapalı (403)
        US->>US: Docker İç Ağında internal çağrı al
        US->>DB: User.xp arttır, gerekirse Level atlat (SQL)
        DB-->>US: Güncelleme başarılı
        US->>US: WebSocket üzerinden anlık bildirim tetikle
    end
```

---

## 3. Oyunlaştırma (Gamification) Sistemi

Servis, kullanıcı bağlılığını artırmak için kapsamlı ödül kuralları içerir:

### XP Dağıtım Kuralları:
*   **Kombin Paylaşımı (Post Create):** +10 XP
*   **Moda Mücadelesi Galibiyeti (Matchup Win):** +50 XP
*   **Mücadele Kaybetme (Matchup Loss):** +10 XP
*   **Mücadele Beraberliği (Matchup Draw):** +15 XP
*   **Takipçi Kazanma (Follower Gained):** +5 XP

### Rütbe Katmanları (League Rank Tiers):
Kullanıcıların mücadelelerden kazandığı Rank Points (RP) değerine göre rütbeleri belirlenir:
1.  **Iron:** 0 - 399 RP
2.  **Bronze:** 400 - 799 RP
3.  **Silver:** 800 - 1199 RP
4.  **Gold:** 1200 - 1599 RP
5.  **Platinum:** 1600 - 1999 RP
6.  **Diamond:** 2000+ RP

---

## 4. Akıllı Seri (Streak) Koruması

Vibe, kullanıcıların günlük paylaşım serilerini (streak) sürdürmelerini teşvik ederken, hayatın getirdiği aksaklıkları tolere eden bir "Dondurma (Freeze)" mekanizmasına sahiptir:
*   Kullanıcı her gün kombin paylaştıkça serisi artar.
*   Haftada en fazla **2 kez** paylaşım yapılmayan günler sistem tarafından otomatik olarak dondurulur (streak_saves_used).
*   Seri bozulmadan korunur ve arayüzde 7 günlük takvim görseli üzerinde dondurulduğu gösterilir (streak_week_mask).

---

## 5. Diğer Servisler ile Entegrasyon

User Service, sistemin ortak veri sağlayıcısıdır:
*   **Profil Hydration:** Content ve League servisleri kullanıcıların sadece ID'lerini saklar. Listeleme yaparken bu servisler User Service'in `/internal/users` endpoint'ini batch olarak çağırarak kullanıcı adlarını ve profil fotoğraflarını çekip zenginleştirir.
*   **Ödül İşleme:** League Service bir mücadele sonuçlandırdığında User Service'in `/internal/users/{id}/award` uç noktasına HTTP POST isteği göndererek ilgili kullanıcının XP ve RP hanesini günceller.
