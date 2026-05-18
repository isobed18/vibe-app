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
