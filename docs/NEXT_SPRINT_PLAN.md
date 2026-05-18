# Vibe — Sonraki Sprint Planı

**Mevcut durum:** Tüm backend (monolith + microservices) ve frontend feature'ları tamamlandı.  
**Branch:** `feature/social-battles-microservices`

---

## Öncelik Sıralaması

### 🔴 SPRINT 1 — Microservice Olgunlaştırma (1-2 gün)

#### 1.1 Docker Healthcheck Düzeltmesi
- **Sorun:** Python slim image'da `curl` yok → container "unhealthy" görünüyor
- **Çözüm:** Dockerfile'lara `curl` ekle ya da Python'la healthcheck yaz
```dockerfile
# Seçenek A: curl ekle
RUN apt-get install -y curl
# Seçenek B: Python ile
HEALTHCHECK CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:PORT/health')"
```

#### 1.2 Username Hydration (Cross-service)
- **Sorun:** `GET /leagues/{id}` ve WS standings `username` yerine `user_id` gösteriyor
- **Çözüm:** league-service'in `GET /leagues/{id}` endpoint'inde user-service'e batch HTTP çağrısı:
  ```python
  # league_svc/routers/leagues.py
  user_ids = [m.user_id for m in members]
  # GET {USER_SERVICE_URL}/internal/users?ids=id1,id2,...
  usernames = fetch_usernames(user_ids)  # {user_id: username}
  ```
- **Gerekli:** user-service'e `GET /internal/users?ids=...` endpoint'i ekle

#### 1.3 Inter-service XP/RP Entegrasyonu
- **Sorun:** league-service matchup resolve ediyor ama user-service'deki XP/RP güncellenmiyor
- **Çözüm:** `league_svc/core/points.py` → `resolve_matchup()` sonunda:
  ```python
  # Winner: +50 XP, +25 RP
  httpx.post(f"{USER_SERVICE_URL}/internal/users/{winner_id}/award",
             json={"xp": 50, "rp": 25, "reason": "matchup_win"})
  # Loser: +10 XP, -10 RP
  httpx.post(f"{USER_SERVICE_URL}/internal/users/{loser_id}/award",
             json={"xp": 10, "rp": -10, "reason": "matchup_loss"})
  ```
- **Gerekli:** user-service'e `POST /internal/users/{id}/award` endpoint'i ekle

#### 1.4 Frontend API Path Düzeltmeleri
- **Sorun:** `api.ts` bazı endpoint'leri yanlış path ile çağırıyor
- **Değişiklikler:**
  - `postsApi.feed` → `/posts/feed` (şu an `/posts` olabilir)
  - `swipeApi.items` → `/swipe/feed` (şu an `/swipe/items` olabilir)

---

### 🟡 SPRINT 2 — Test Altyapısı & CI/CD (2-3 gün)

#### 2.1 Otomatik Entegrasyon Testleri
- `tests/test_gateway_routes.py` — Tüm 15 endpoint'i test et
- `tests/test_auth_flow.py` — Register → Login → Me → Follow → Unfollow
- `tests/test_battle_flow.py` — Season → League → Matchup → Rate → Resolve
- Araç: `pytest` + `httpx.AsyncClient`

#### 2.2 GitHub Actions CI Pipeline
```yaml
# .github/workflows/ci.yml
on: [push, pull_request]
jobs:
  test:
    services:
      - docker-compose up -d
    steps:
      - pip install pytest httpx
      - pytest tests/
  lint:
    - ruff check vibe_api/ services/
```

#### 2.3 Sim Script'leri Microservice Uyumluluğu
- `sim_week.py` şu an direkt DB'ye yazıyor (monolith için)
- Microservice modunda HTTP API üzerinden çalışacak versiyonu: `scripts/sim_week_http.py`
- Örnek: `POST /seasons` → `POST /seasons/{id}/launch` → `POST /vibes` → `POST /posts` → `PUT /ratings` → `POST /leagues/{id}/matchups/resolve`

---

### 🟢 SPRINT 3 — Production Hazırlığı (3-5 gün)

#### 3.1 SQLite → PostgreSQL Geçişi
- Her servis için `asyncpg` + `alembic` migration'ları
- `docker-compose.prod.yml` — PostgreSQL container'ları ekle
- Connection string: `postgresql+asyncpg://user:pass@db/dbname`

#### 3.2 Secrets & Config Yönetimi
- `.env` dosyaları → Docker Secrets veya AWS SSM
- `SECRET_KEY` rotation stratejisi
- Rate limiting (nginx `limit_req_zone`)

#### 3.3 Video Upload Pipeline
- Şu an video'lar content-service'in local disk'ine gidiyor
- Production: S3 (veya Cloudflare R2) + presigned URL'ler
- `content_svc/services/storage.py` → S3 backend
- CDN üzerinden serve (`cloudfront.net/...`)

#### 3.4 Push Notifications
- Expo Push Notification Service entegrasyonu
- `user-service` bildirim gönderdiğinde aynı zamanda Expo token'ına push gönder
- `POST https://exp.host/--/api/v2/push/send`

---

### 🔵 SPRINT 4 — Proje Sunumu Hazırlığı (1 gün)

#### 4.1 Mimari Diyagramı (CENG-442 için)
- `docs/architecture.drawio` veya `docs/architecture.png`
- Katmanlar: Client → Gateway → Services → DBs
- Inter-service call akışları (ok diyagramı)

#### 4.2 API Dokümantasyonu
- Her servis `/docs` endpoint'i zaten var (Swagger UI)
- `docs/API_REFERENCE.md` — tüm servislerin endpoint listesi
- Postman collection: `docs/vibe-api.postman_collection.json`

#### 4.3 Demo Senaryosu Script'i
```bash
# 1. Servisleri başlat
docker-compose up -d

# 2. Demo verisi oluştur
python scripts/sim_week.py --users 10 --fast

# 3. Frontend'i başlat
cd vibe-app && npx expo start

# 4. Canlı demo: register → post → rate → battle
```

---

## Dosya Değişiklik Planı (Sprint 1)

| Dosya | Değişiklik |
|---|---|
| `services/user-service/user_svc/routers/users.py` | `POST /internal/users/{id}/award` ekle |
| `services/user-service/user_svc/routers/users.py` | `GET /internal/users?ids=...` ekle |
| `services/league-service/league_svc/routers/leagues.py` | `GET /{id}` → username hydration |
| `services/league-service/league_svc/routers/websocket.py` | standings username hydration |
| `services/league-service/league_svc/core/points.py` | `resolve_matchup()` → httpx XP/RP call |
| `services/*/Dockerfile` | healthcheck düzelt (curl veya python) |
| `vibe-app/src/services/api.ts` | path fix'leri |

---

## Öneri: Hangi Sprint'ten Başlayalım?

**CENG-442 sunumu yakınsa** → Sprint 4'ten başla (hızlı demo + mimari diyagram)  
**Teknik olgunluk öncelikliyse** → Sprint 1 (inter-service entegrasyon tamamlansın)  
**Her ikisi de** → Sprint 1.4 + Sprint 4 paralel (1 günde biter)
