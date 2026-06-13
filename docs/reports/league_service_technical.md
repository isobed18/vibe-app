# League Service (Lig & Eşleştirme Servisi)
## Teknik Derinlik ve Geliştirici Raporu

---

## 1. Veritabanı Şeması ve Modeller

League Service rekabetçi sıralamayı, sezonları ve maçları `league.db` SQLite veritabanında yönetir.

```mermaid
erDiagram
    SEASONS {
        string id PK
        string name
        datetime start_date
        datetime end_date
        boolean is_active
    }
    LEAGUES {
        string id PK
        string name
        string description
        string creator_id "Referans String"
        string league_type "public | private"
        string rank_tier "iron..diamond"
        boolean is_rank_league
        string season_id FK
    }
    LEAGUE_MEMBERS {
        string id PK
        string league_id FK
        string user_id "Referans String"
        int points
        int rank
        int wins
        int losses
    }
    MATCHUPS {
        string id PK
        string league_id FK
        string vibe_id "Referans String"
        string challenger_id "Referans String"
        string challenger_post_id "Referans String"
        string opponent_id "Referans String"
        string opponent_post_id "Referans String"
        string winner_id "Referans String"
        string status "pending | active | resolved"
        datetime created_at
        datetime resolved_at
    }
    RANKED_QUEUE {
        string id PK
        string user_id "Referans String"
        string vibe_id "Referans String"
        string post_id "Referans String"
        string status "waiting | matched | expired"
        datetime joined_at
    }
    SEASONS ||--o{ LEAGUES : "contains"
    LEAGUES ||--o{ LEAGUE_MEMBERS : "has"
    LEAGUES ||--o{ MATCHUPS : "schedules"
```

---

## 2. API Endpoints Catalog (Uç Noktalar Kataloğu)

| Metot | Yol | Auth | Açıklama |
| :--- | :--- | :--- | :--- |
| `POST` | `/seasons` | Var (Admin) | Yeni bir sezon oluşturur. |
| `GET` | `/seasons` | Var | Tüm sezonları listeler. |
| `GET` | `/seasons/active` | Var | Şu anki aktif sezonu döner. |
| `POST` | `/seasons/{id}/launch` | Var (Admin) | Sezonu başlatır, kullanıcıları liglere dağıtır. |
| `POST` | `/seasons/{id}/close` | Var (Admin) | Sezonu kapatır, rütbe ödüllerini dağıtır. |
| `POST` | `/leagues` | Var | Genel veya özel lig oluşturur. |
| `GET` | `/leagues` | Var | Ligleri arar veya kullanıcının liglerini döner (`?my_leagues=true`). |
| `GET` | `/leagues/{id}` | Var | Lig detaylarını ve üyelerin puan durumunu (sıralı) getirir. |
| `POST` | `/leagues/{id}/join` | Var | Bir lige katılır (Özelse `join_code` gerekir). |
| `POST` | `/leagues/{id}/leave` | Var | Ligden ayrılır. |
| `POST` | `/leagues/{id}/matchups/generate` | Var (Creator) | Lig üyeleri arasında Vibe bazlı round-robin maçları kurar. |
| `GET` | `/leagues/{id}/matchups` | Var | Ligdeki maçları listeler. |
| `POST` | `/leagues/{id}/matchups/resolve` | Var (Creator) | Ligdeki bekleyen tüm maçları topluluk puanlarına göre sonuçlandırır. |
| `GET` | `/battles/active` | Var | Kullanıcının aktif liglerdeki aktif savaşlarını listeler. |
| `GET` | `/battles/{matchup_id}` | Var | Karşılaşma detayını her iki post bilgisiyle döner. |
| `GET` | `/feed/battles` | Var | Anasayfada gösterilen aktif düello kartları akışını döner. |

### İç Servis Uç Noktaları (Gateway Tarafından Bloke Edilir)

| Metot | Yol | Açıklama |
| :--- | :--- | :--- |
| `POST` | `/internal/ranked/enter` | Content Service post paylaştığında otomatik sıraya ekleme ucu. |
| `POST` | `/internal/matchups/attach-post` | Özel lig maçlarına kombin bağlama ucu. |

---

## 3. Detaylı ELO Puanlama Hesaplaması (`core/points.py`)

Karşılaşmaların sonuçlandırılması (`resolve_matchup`) aşağıdaki matematiksel adımlarla hesaplanır:

### A. Beklenen Skor (Expected Score) Hesaplaması
Oyuncuların güncel rütbe puanlarına (RP) göre kazanma olasılıkları istatistiksel olarak hesaplanır:
$$E_A = \frac{1}{1 + 10^{\frac{RP_B - RP_A}{400}}}$$
$$E_B = \frac{1}{1 + 10^{\frac{RP_A - RP_B}{400}}}$$

### B. Gerçekleşen Skor (Actual Score) Ağırlığı
Kazanma/Kaybetme durumu, kazananın Content Service'ten çekilen ortalama yıldız puanıyla ($S_W \in [1, 5]$) ağırlıklandırılır:
$$A_{Winner} = \frac{S_W}{5.0}$$
$$A_{Loser} = 1.0 - \frac{S_W}{5.0}$$

### C. RP Değişimi (RP Delta) Hesaplaması
Kullanıcının rütbesine bağlı $K$-Faktörü seçilir ve nihai RP değişimi hesaplanır:
$$\Delta RP_{Winner} = \text{round}(K \times (A_{Winner} - E_{Winner}))$$
$$\Delta RP_{Loser} = \text{round}(K \times (A_{Loser} - E_{Loser}))$$

*   **Sınırlar (Caps & Floors):** Galibiyet puan kazanımı $[+4, +50]$, mağlubiyet puan kaybı $[-3, -45]$ sınırları arasında kırpılır.
*   **Vibe Katsayıları:** Haftalık temalı lig maçlarında galibiyet/mağlubiyet RP değişimleri $1.5\times$ ile çarpılır (`WEEKLY_VIBE_RP_MULT`). Serbest düellolarda ise RP değişimi $0.5\times$ ile çarpılarak küresel sıralama üzerindeki etkisi azaltılır (`FREESTYLE_RP_MULT`).

---

## 4. Zamanlanmış Arka Plan Görevleri (Background Tasks)

FastAPI'nin `lifespan` olay yöneticisi (Lifespan Event Manager) kullanılarak servis başlarken asenkron bir kuyruk temizlik görevi başlatılır ve servis kapanırken iptal edilir:

```python
async def _expire_ranked_queue():
    while True:
        try:
            await asyncio.sleep(300)  # Her 5 dakikada bir çalışır
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
            db = SessionLocal()
            # 30 dakikadan uzun süredir sırada bekleyen eşleşmemiş istekler 'expired' yapılır.
            # ...
        except asyncio.CancelledError:
            break
```

---

## 5. Canlı Lig WebSocket Yönetimi (`websocket.py`)

Lig sıralaması ve maç etkinlikleri için `/ws/leagues/{id}?token=<JWT>` uç noktası üzerinden anlık yayın (broadcast) kurgulanmıştır.
*   **Bağlantı Gruplama:** `LeagueConnectionManager` her `league_id` için bağlı WebSocket istemci listesini ayrı tutar.
*   **Yayın Tipleri:** `standing_update` (standings değiştiğinde), `rating_update` (maçtaki kombinlerden birine yeni puan geldiğinde), `matchup_resolved` (maç sonuçlandığında).

---

## 6. Dairesel Sağlık Kontrolü Engelleme Stratejisi

Mikroservis sistemlerinde Servis A'nın Servis B'yi kontrol etmesi, Servis B'nin de Servis A'yı kontrol etmesi dairesel kilitlenmeye (circular dependency crash) yol açabilir. Bunun önüne geçmek için League Service, bağımlı servislerin `/health` uç noktasını değil, FastAPI `/docs` (Swagger UI) adresini hafif bir HTTP GET ile çağırır:

```python
for name, url in [("user_service", USER_SERVICE_URL), ("content_service", CONTENT_SERVICE_URL)]:
    try:
        r = _httpx.get(f"{url}/docs", timeout=1.5, follow_redirects=False)
        checks[name] = "ok" if r.status_code in (200, 307) else f"http_{r.status_code}"
    except Exception:
        checks[name] = "unreachable"
```
Bu sayede dairesel sağlık zinciri oluşturulmadan servislerin ayakta ve erişilebilir olduğu doğrulanır.
