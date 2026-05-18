# Vibe Microservices — Servis Kontrol Raporu

**Tarih:** 2026-05-19  
**Branch:** `feature/social-battles-microservices`  
**Ortam:** Docker Compose (local)

---

## Servis Sağlık Durumu

| Servis | Port | Durum | Not |
|---|---|---|---|
| gateway (nginx) | 8000 | ✅ Sağlıklı | Tüm route'ları doğru dağıtıyor |
| user-service | 8001 | ✅ Sağlıklı | Auth, follow, XP, bildirim |
| content-service | 8002 | ✅ Sağlıklı | Post, rating, vibe |
| league-service | 8003 | ✅ Sağlıklı | Lig, sezon, battle, WebSocket |
| ai-service | 8004 | ✅ Sağlıklı | Swipe, öneri, stil profili |

> **Not:** Docker healthcheck `curl` yokluğu nedeniyle "unhealthy" gösteriyor — bu yanlış pozitif. Tüm servisler HTTP ile doğrulandı.

---

## Uçtan Uca Endpoint Testleri (Gateway üzerinden)

| Endpoint | Yönlendirme | HTTP | Sonuç |
|---|---|---|---|
| `GET /health` | gateway | 200 | ✅ |
| `POST /auth/register` | user-service | 201 | ✅ |
| `POST /auth/login` | user-service | 200 | ✅ |
| `GET /auth/me` | user-service | 200 | ✅ |
| `GET /users/me` | user-service | 200 | ✅ |
| `GET /users/me/xp` | user-service | 200 | ✅ |
| `GET /notifications` | user-service | 200 | ✅ |
| `GET /seasons` | league-service | 200 | ✅ |
| `GET /leagues` | league-service | 200 | ✅ |
| `GET /battles/active` | league-service | 200 | ✅ |
| `GET /feed/battles` | league-service | 200 | ✅ |
| `GET /posts/feed` | content-service | 200 | ✅ |
| `GET /swipe/feed` | ai-service | 200 | ✅ |
| `GET /swipe/stats` | ai-service | 200 | ✅ |
| `GET /ai/style-profile` | ai-service | 200 | ✅ |
| `GET /vibes/current` | content-service | 404 | ⚠️ Veri yok (beklenen) |

**Sonuç: 15/16 ✅ — 1 veri eksikliği (kod hatası değil)**

---

## Düzeltilen Bug'lar (bu seansta)

| # | Sorun | Çözüm |
|---|---|---|
| 1 | `content-service`: `Post.vibe_id` FK yoktu → mapper crash | `ForeignKey("vibes.id")` geri eklendi |
| 2 | `ai-service`: `SwipeAction.item_id` FK yoktu → mapper crash | `ForeignKey("swipe_items.id")` geri eklendi |
| 3 | `nginx`: `/feed/battles` → content-service'e gidiyordu (404) | `/feed/battles` kuralı `^/(posts|feed)` bloğundan önceye alındı |
| 4 | `user-service`: `pydantic[email]` eksikti → ImportError | `requirements.txt` güncellendi |
| 5 | Gateway config reload edilmemişti → eski nginx config | `docker-compose restart gateway` yapıldı |

---

## Bilinen Sınırlılıklar (Sonraki Sprint)

| # | Konu | Açıklama |
|---|---|---|
| 1 | Docker healthcheck | Python slim image'da `curl` yok; `wget` veya Python HTTP check gerekli |
| 2 | `GET /leagues` üye detayı | username user-service'den çekilmiyor, `user_id` gösteriliyor |
| 3 | WS standings | Username user-service'den çekilmiyor, `user_id` gösteriliyor |
| 4 | Inter-service XP/RP | Matchup resolve sonrası user-service'e XP/RP HTTP çağrısı henüz yok |
| 5 | Sezon lansmanı | `/seasons/{id}/launch` admin token kontrolü (monolitten farklı) |
| 6 | Frontend `api.ts` | `/posts` → `/posts/feed`, `/swipe/items` → `/swipe/feed` güncellenmeli |
