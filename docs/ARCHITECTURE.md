# Vibe — Microservice Architecture

## CENG-442 — Software Architecture & Design

---

## Overview

Vibe is a social fashion battle platform built with a microservice architecture.
Users post outfit videos, receive community ratings, and compete in weekly leagues.
The system consists of 5 independently deployable services behind an Nginx gateway.

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLIENT LAYER                            │
│                                                                 │
│    ┌──────────────────────────────────────────────────┐        │
│    │        React Native App (Expo)                    │        │
│    │     iOS / Android / Web                           │        │
│    │  • HTTP requests via axios (REST API)             │        │
│    │  • WebSocket (native WS API for real-time)        │        │
│    └──────────────┬───────────────────────────────────┘        │
└───────────────────┼─────────────────────────────────────────────┘
                    │ HTTP / WebSocket
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                       GATEWAY LAYER                             │
│                                                                 │
│    ┌──────────────────────────────────────────────────┐        │
│    │           Nginx Reverse Proxy                     │        │
│    │                Port 8000                          │        │
│    │                                                   │        │
│    │  Route rules (regex, first match wins):           │        │
│    │  /auth, /users, /follows, /notifications          │        │
│    │    → user-service:8001                            │        │
│    │  /feed/battles                                    │        │
│    │    → league-service:8003 (before /feed/* rule)   │        │
│    │  /posts, /ratings, /vibes, /feed, /uploads        │        │
│    │    → content-service:8002                         │        │
│    │  /leagues, /seasons, /battles                     │        │
│    │    → league-service:8003                          │        │
│    │  /swipe, /ai, /recommend                          │        │
│    │    → ai-service:8004                              │        │
│    │  /ws/leagues/*  → league-service (WS upgrade)    │        │
│    │  /ws/notifications → user-service (WS upgrade)   │        │
│    └──────────────────────────────────────────────────┘        │
└─────────────────────────────────────────────────────────────────┘
                    │ Internal Docker network (vibe-net)
    ┌───────────────┼───────────────────────────────────────┐
    │               │               │               │       │
    ▼               ▼               ▼               ▼       │
┌────────┐   ┌───────────┐   ┌──────────┐   ┌──────────┐  │
│ user   │   │ content   │   │ league   │   │  ai      │  │
│service │   │ service   │   │ service  │   │ service  │  │
│ :8001  │   │  :8002    │   │  :8003   │   │  :8004   │  │
│        │   │           │   │          │   │          │  │
│ SQLite │   │ SQLite    │   │ SQLite   │   │ SQLite   │  │
│user.db │   │content.db │   │league.db │   │ ai.db    │  │
└────────┘   └───────────┘   └──────────┘   └──────────┘  │
    │                              │                        │
    │◄─────── httpx (internal) ───►│                        │
    │   /internal/users?ids=...    │                        │
    │   /internal/users/{id}/award │                        │
    │                              │◄──────────────────────►│
    │                              │  /posts/{id} for       │
    │                              │  avg_rating lookup     │
    └──────────────────────────────┴────────────────────────┘
```

---

## Service Responsibilities

### user-service (Port 8001)
**Domain:** Identity, Authentication, Social Graph, XP/Rank, Push Notifications

| Component | Details |
|---|---|
| **Auth** | JWT (HS256), bcrypt password hashing, token expiry 7 days |
| **Users** | Profile, XP level progress, rank tier (Iron→Diamond) |
| **Follows** | Follower/following graph, denormalized counts |
| **Notifications** | Persistent notification store (type, title, body, read status) |
| **Push Notifications** | Expo Push API integration; token stored per user; sent on battle events |
| **XP System** | 9 sources (post, rating, matchup, follow, season reward) |
| **Rank System** | 6 tiers (Iron→Diamond), ELO-based rank points |
| **Internal API** | `GET /internal/users?ids=...` (incl. rank_points), `POST /internal/users/{id}/award`, `POST /internal/users/{id}/notify` |
| **DB** | `user.db` — users (push_token col), user_follows, notifications, xp_ledger |

### content-service (Port 8002)
**Domain:** Content Creation & Discovery

| Component | Details |
|---|---|
| **Posts** | MP4 video upload, caption, visibility (public/league/private) |
| **Ratings** | 1–5 star community ratings, avg_rating computed in-service |
| **Vibes** | Weekly theme prompts (theme, description, time-bounded) |
| **Feed** | Paginated post feed with following filter support |
| **Uploads** | Local disk storage at `/uploads` (S3-ready via storage.py) |
| **DB** | `content.db` — posts, ratings, vibes |

### league-service (Port 8003)
**Domain:** Competition, Leagues, Ranked Matchmaking, ELO

| Component | Details |
|---|---|
| **Leagues** | Public/private leagues, join code, max members |
| **Seasons** | Rank league creation, user assignment, season lifecycle |
| **Matchups** | Round-robin generation, status (pending→active→resolved) |
| **Ranked Queue** | Auto-matchmaking: any public post enters the ranked queue; ±300 RP window; oldest-first opponent selection |
| **ELO Points** | `resolve_matchup()` → fetches avg_rating from content-service, computes ELO delta (`K × (actual − expected)`), awards XP+RP, sends push notification |
| **Queue Expiry** | Background asyncio task: expires `waiting` entries older than 30 min (runs every 5 min) |
| **WebSocket** | `ConnectionManager` — league rooms + user channels. Broadcasts `standing_update`, `rating_update`, `matchup_resolved` events |
| **Internal API** | `POST /internal/ranked/enter` (auto-matchmaking), `POST /internal/matchups/attach-post` |
| **Username hydration** | Batch-fetches usernames from user-service via `fetch_usernames()` |
| **DB** | `league.db` — leagues, seasons, league_members, matchups, ranked_queue |

### ai-service (Port 8004)
**Domain:** Personalized Recommendations

| Component | Details |
|---|---|
| **Swipe** | Tinder-style swipe feed of outfit items |
| **Style Profile** | User preference analysis from swipe history |
| **Recommendations** | Content-based filtering by style tags |
| **Seed** | Admin endpoint to seed swipe items from content-service |
| **DB** | `ai.db` — swipe_items, swipe_actions |

### gateway (Port 8000)
**Domain:** Reverse Proxy & Routing

| Component | Details |
|---|---|
| **Nginx** | Version 1.27-alpine |
| **Routing** | Regex location blocks, strict ordering |
| **WebSocket** | Transparent proxy with HTTP/1.1 upgrade headers |
| **Health** | `GET /health` → inline response (no upstream hit) |
| **Upload size** | `client_max_body_size 200M` |

---

## Inter-Service Communication

```
SYNCHRONOUS (httpx, in-request):
  content-service → league-service:
    POST /internal/ranked/enter           (auto-enter ranked queue on post create)

  league-service → user-service:
    GET  /internal/users?ids=id1,id2      (batch username + rank_points hydration)
    POST /internal/users/{id}/award        (XP+RP after matchup resolve)
    POST /internal/users/{id}/notify       (in-app notification + Expo push)

  league-service → content-service:
    GET  /posts/{id}                       (avg_rating for ELO matchup scoring)

FIRE-AND-FORGET (non-blocking side effects):
  content-service → league-service:  enter_ranked_queue() — never blocks post creation
  league-service → user-service:     _notify_user() — never blocks matchup resolution

BACKGROUND TASKS:
  league-service:  asyncio task — expire stale ranked queue entries every 5 minutes

ASYNCHRONOUS (WebSocket, persistent):
  Frontend ↔ league-service:  /ws/leagues/{league_id}
  Frontend ↔ user-service:    /ws/notifications

PUSH NOTIFICATIONS (Expo Push API):
  user-service → https://exp.host/--/api/v2/push/send
  Triggered by: /internal/users/{id}/notify (send_push=True)
  Events: battle_matched, matchup_resolved

SHARED SECRET:
  JWT SECRET_KEY is identical across all services (via docker-compose env var).
  Each service validates tokens locally without calling user-service.
```

---

## Data Isolation Strategy

| Rule | Rationale |
|---|---|
| Each service has its own SQLite DB | True service independence, no shared schema |
| Cross-service references = plain String columns | No SQLAlchemy ForeignKey constraints across DBs |
| Same-service references = ForeignKey + relationship() | ORM features work within a service boundary |
| No shared ORM models | Services import nothing from each other's packages |

---

## Technology Stack

| Layer | Technology |
|---|---|
| API Framework | FastAPI 0.115 (Python 3.11) |
| ORM | SQLAlchemy 2.0 (sync, with SQLite) |
| Auth | python-jose (JWT HS256) + bcrypt |
| HTTP client | httpx 0.27 (sync, for inter-service calls) |
| WebSocket | FastAPI WebSocket + uvicorn[standard] |
| Validation | Pydantic 2.9 |
| Gateway | Nginx 1.27-alpine |
| Containerization | Docker + Docker Compose |
| Mobile Frontend | React Native (Expo SDK 52) |
| Frontend HTTP | axios |
| Frontend state | React Context + SecureStore |

---

## ELO Ranking System

Battle outcomes affect rank points using an ELO formula weighted by star ratings:

```
expected_score = 1 / (1 + 10^((opponent_rp − player_rp) / 400))
actual_score   = avg_star_rating / 5.0
rp_delta       = K × (actual_score − expected_score)
```

**K-factors:** Iron/Bronze = 32 · Silver/Gold = 24 · Platinum/Diamond = 16

**Why not flat +25/-10?**
- A 1★ "win" (barely better than opponent) should earn minimal RP
- A 5★ win over a much stronger opponent deserves a large bonus (upset)
- Losing with 4★ against a Diamond-ranked player should cost very little
- This mirrors how competitive games (chess, ranked shooters) handle skill uncertainty

**Floors/Caps:** Win +5 to +60 RP · Loss -3 to -40 RP

---

## Key Design Decisions

### 1. SQLite per service (vs shared PostgreSQL)
- **Why:** Simplifies demo deployment — no external DB dependency
- **Tradeoff:** No complex joins across services; data consistency via HTTP
- **Migration path:** Each service → `asyncpg + PostgreSQL` (Sprint 3.1 plan)

### 2. Synchronous httpx (vs async message queue)
- **Why:** FastAPI endpoints are primarily sync; avoids Celery/Redis complexity for demo
- **Tradeoff:** Matchup resolution blocks if user-service is slow
- **Failure handling:** `fetch_usernames` and `award_user` degrade gracefully — fall back to user_id as username, log warning, don't crash

### 3. JWT shared secret (vs user-service introspection)
- **Why:** Zero round-trips for auth — every service validates tokens locally
- **Tradeoff:** Token revocation requires secret rotation (acceptable for demo)

### 4. Nginx regex routing order
- **Critical rule:** `/feed/battles` location block MUST appear before the generic `/(posts|feed|...)` block because nginx tests regex locations in declaration order (first match wins)

---

## Deployment

```bash
# First run (builds images)
docker-compose up --build

# Background
docker-compose up -d

# Logs
docker-compose logs -f league-service

# Reset everything
docker-compose down -v && docker-compose up --build
```

Service ports:
- **8000** → Gateway (all frontend traffic goes here)
- **8001** → user-service (direct access for debugging)
- **8002** → content-service
- **8003** → league-service
- **8004** → ai-service
