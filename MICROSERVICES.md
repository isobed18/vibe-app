# Vibe — Microservices Architecture

## Overview

```
                        ┌──────────────────────────────────────────────┐
                        │          Nginx Gateway  :8000                │
                        │                                              │
                        │  /auth /users /follows /notifications        │
                        │      → user-service:8001                     │
                        │                                              │
                        │  /posts /ratings /vibes /feed /uploads       │
                        │      → content-service:8002                  │
                        │                                              │
                        │  /leagues /seasons /battles                  │
                        │  /ws/leagues/*                               │
                        │      → league-service:8003                   │
                        │                                              │
                        │  /swipe /ai /recommend                       │
                        │      → ai-service:8004                       │
                        └──────────────────────────────────────────────┘
                                    ↕ JWT (shared SECRET_KEY)
          ┌──────────────────────────────────────────────────────────────┐
          │                                                              │
  ┌───────┴──────┐  ┌────────────────┐  ┌───────────────┐  ┌──────────┐ │
  │ user-service │  │content-service │  │league-service │  │ai-service│ │
  │   :8001      │  │    :8002       │  │    :8003      │  │  :8004   │ │
  │              │  │                │  │               │  │          │ │
  │  user.db     │  │  content.db    │  │  league.db    │  │  ai.db   │ │
  └──────────────┘  └────────────────┘  └───────────────┘  └──────────┘ │
          │                                                              │
          └──────────────────────────────────────────────────────────────┘
                            Internal HTTP calls (httpx)
```

## Services

| Service         | Port | DB file      | Owns |
|-----------------|------|--------------|------|
| user-service    | 8001 | user.db      | Users, Follows, Notifications, XP, Rank |
| content-service | 8002 | content.db   | Posts, Ratings, Vibes, Feed |
| league-service  | 8003 | league.db    | Leagues, Seasons, Matchups, Battles, WebSocket |
| ai-service      | 8004 | ai.db        | SwipeItems, SwipeActions, Recommendations |

## Quick Start

```bash
# 1. Copy and configure env
cp .env.example .env

# 2. Build and start all services
docker-compose up --build

# 3. Check health
curl http://localhost:8000/health       # gateway
curl http://localhost:8001/health       # user-service
curl http://localhost:8002/health       # content-service
curl http://localhost:8003/health       # league-service
curl http://localhost:8004/health       # ai-service

# 4. Register a user (through gateway)
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username":"testuser","email":"test@vibe.app","password":"vibe123"}'
```

## Development (run monolith locally)

For local development without Docker, the monolith at `vibe_api/` still works:

```bash
cd C:\Users\ishak\WardrobeAware
python run_vibe.py   # or: uvicorn vibe_api.main:app --reload --port 8000
```

## Inter-Service Communication

Services communicate over HTTP using `httpx`. The `SECRET_KEY` is shared across all services so JWT tokens issued by user-service are valid everywhere.

**Key call patterns:**

| From           | To              | When |
|----------------|-----------------|------|
| league-service | content-service | Fetching post avg_rating for matchup resolve |
| league-service | user-service    | Awarding XP/RP after matchup resolve |
| content-service| league-service  | Notifying WS after rating update |
| ai-service     | content-service | Fetching posts for recommendation feed |

## Production Patterns (industry-standard, demo-ready)

### Observability — Prometheus + Grafana

Every service exposes `GET /metrics` (Prometheus format) with:

- `vibe_http_requests_total{service, method, path, status}`
- `vibe_http_request_duration_seconds{service, method, path}` (histogram)
- `vibe_http_requests_in_progress{service}`

Path labels use the FastAPI **route template** (`/posts/{post_id}`), not the raw
URL, so label cardinality stays bounded. Start the monitoring stack with:

```bash
docker compose --profile observability up -d
# Prometheus → http://localhost:9090   Grafana → http://localhost:3001 (admin / vibe_admin)
```

Prometheus discovers ai-service replicas via **DNS service discovery**
(`dns_sd_configs` on the compose DNS name), so scaled replicas are scraped
individually without config changes.

### Horizontal scaling — distributed AI service

The ai-service is stateless per request (JWT auth with a shared secret, wardrobe
data fetched over HTTP, recommendation cache in Redis), so it scales out:

```bash
docker compose -f docker-compose.yml -f docker-compose.scale.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.scale.yml up -d --scale ai-service=4
```

Load balancing: the gateway proxies to the compose DNS name `ai-service`, and
Docker's embedded DNS returns all replica IPs. Because nginx uses a *variable*
`proxy_pass` with `resolver 127.0.0.11 valid=5s`, it re-resolves every 5 s and
round-robins requests across replicas — scaling up/down needs **no nginx change**.
Each replica reports its container hostname in `GET /health` (`instance` field),
which makes the distribution visible in a demo.

### Shared cache — Redis (cache-aside)

Expensive Polyvore CIR recommendations are cached in Redis (`REDIS_URL`,
TTL `RECOMMENDATION_CACHE_TTL`, default 600 s) so any replica can serve a hit
produced by another. The cache degrades gracefully: if Redis is down the
services keep working uncached.

### Resilience — retries + circuit breaker

Inter-service calls from ai-service go through `ai_svc/core/http_client.py`:

- **Retries with exponential backoff + jitter** — idempotent GETs retry on
  connect errors and 502/503/504; POSTs retry only on connect-level failures.
- **Per-host circuit breaker** — after 5 consecutive failures the circuit opens
  for 15 s and requests fail fast (no thread pile-up on a dead dependency),
  then a half-open probe decides whether to close it. Circuit states are
  surfaced in `GET /health` (`circuits` field).

### Gateway hardening

- Rate limiting per route class (auth 10 r/m, uploads 20 r/m, API 120 r/m).
- Security headers (X-Frame-Options, nosniff, Referrer-Policy, …).
- **Internal route blocking**: URIs matching `/internal/` or `*/callback` return
  403 at the gateway. Service-to-service endpoints (wardrobe embedding export,
  AI processing callbacks, batch user lookups) are unauthenticated by design and
  must only be reachable on the internal Docker network.

## AI Recommendation Modes (Outfit Transformer)

| Mode | Endpoint | Model task | Seeds |
|---|---|---|---|
| Dolaptan kombin | `GET /ai/wardrobe/recommend` | CP (compatibility) | 0..N pinned items (`item_ids`) |
| Dolaptan tamamla | `GET /ai/wardrobe/recommend/complete` | CIR | 1..N items (`item_ids`) |
| Polyvore katalog | `GET /ai/wardrobe/recommend/polyvore` | CIR + KNN | 1..N items (`item_ids`) |

Polyvore retrieval is **taxonomy-aware**: without an explicit `target_category`
the catalog is queried once per taxonomy slot (tops / bottoms / outerwear /
shoes / bags / accessories / all-body), skipping the classes the seed items
already cover (an all-body seed also covers tops+bottoms). The response contains
`suggestions_by_category` — one ranked shelf per missing class — so a single
dominant class can no longer monopolize the global top-K. "Dolaptan tamamla"
applies the same rule to the user's own wardrobe: candidates from already-covered
classes are excluded and results are grouped per class.

## Adding a New Feature

1. Decide which service owns the new data.
2. Add model to that service's `models/`.
3. Add router + schema.
4. If other services need the data, expose an HTTP endpoint (not direct DB access).
5. Update `nginx.conf` if new URL prefix is needed.
6. Rebuild: `docker-compose up --build <service-name>`

## Simulation Scripts (still work against monolith)

```bash
# Run against monolith (fastest for dev/test):
python scripts/sim_week.py --users 20 --fast
python scripts/sim_close_season.py

# For microservices, point scripts at the gateway:
# (scripts currently use direct DB — future enhancement)
```

## File Structure

```
services/
├── gateway/
│   └── nginx.conf
├── user-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   └── user_svc/
│       ├── config.py / database.py
│       ├── models/  (user, follow, notification)
│       ├── routers/ (auth, users, follows, notifications)
│       ├── schemas/ (user, follow, notification)
│       └── core/    (auth, security, xp, rank, notifications)
├── content-service/
│   ├── Dockerfile / requirements.txt / main.py
│   └── content_svc/
│       ├── models/  (post, rating, vibe)
│       ├── routers/ (posts, ratings, vibes)
│       ├── schemas/ (post, rating, vibe)
│       ├── core/    (auth, points)
│       └── services/(storage)
├── league-service/
│   ├── Dockerfile / requirements.txt / main.py
│   └── league_svc/
│       ├── models/  (league → Season, League, LeagueMember, Matchup)
│       ├── routers/ (leagues, seasons, battles, websocket)
│       ├── schemas/ (league, battle)
│       └── core/    (auth, points, seasons, rank)
└── ai-service/
    ├── Dockerfile / requirements.txt / main.py
    └── ai_svc/
        ├── models/  (swipe)
        ├── routers/ (swipe, ai)
        ├── schemas/ (swipe)
        ├── core/    (auth)
        └── services/(ai_service)
```
