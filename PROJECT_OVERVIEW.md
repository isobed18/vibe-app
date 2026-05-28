# Vibe App — Project Overview

> Full architecture reference. Read after `READ_THIS_FIRST.md`.

---

## System Architecture

```
Mobile App (React Native / Expo)
          │  HTTPS
          ▼
┌─────────────────────────────┐
│   Gateway  :8000  (Nginx)   │  ← rate limiting, security headers, TLS termination
└──────┬──────┬──────┬────────┘
       │      │      │      │
  :8001│ :8002│ :8003│ :8004│
┌──────▼┐┌────▼──┐┌───▼───┐┌──▼────┐
│ user  ││content││league ││  ai   │
│service││service││service││service│
└───┬───┘└───┬───┘└───┬───┘└───────┘
    │  SQLite │  SQLite│  SQLite  SQLite
  user.db content.db league.db  ai.db
```

Inter-service calls are **synchronous HTTP** (httpx, 3s timeout, graceful fallback).  
No message queue currently — failures are logged and callers continue.

---

## Services

### `user-service` (port 8001)
**Owns**: users, auth, follows, XP/level/rank, notifications, WebSocket (per-user)

| Router | Prefix | Key endpoints |
|---|---|---|
| auth | `/auth` | register, login, me |
| users | `/users` | me, me/xp, {id}/profile, {id}/followers, {id}/following |
| follows | `/follows` | POST/DELETE /{user_id} |
| notifications | `/notifications` | list, mark read, mark all read |
| internal | `/internal` | batch user lookup, award XP/RP (no auth, service-to-service only) |
| websocket | `/ws` | `/ws/notifications?token=JWT` |

**DB tables**: `users`, `user_follows`, `notifications`

**XP sources**:
| Event | XP |
|---|---|
| Post create | +10 |
| Matchup win | +50 |
| Matchup loss | +10 |
| Matchup draw | +15 |
| Follower gained | +5 |

**Rank tiers**: Iron (0-399 RP) · Bronze (400-799) · Silver (800-1199) · Gold (1200-1599) · Platinum (1600-1999) · Diamond (2000+)

---

### `content-service` (port 8002)
**Owns**: posts, ratings, vibes, feed, video uploads

| Router | Prefix | Key endpoints |
|---|---|---|
| vibes | `/vibes` | list, create, active |
| posts | `/posts` | create (multipart), feed, mine, {id}, delete |
| ratings | `/ratings` | POST (1-5 stars), get by post |

**DB tables**: `posts`, `ratings`, `vibes`, `vibe_prompts`

**Cross-service calls**:
- `fetch_user_profiles(ids)` → user-service `/internal/users` (username hydration)
- `fetch_followed_ids(user_id)` → user-service `/users/{id}/following` (following feed)
- `award_xp(user_id, 10, "post_create")` → user-service `/internal/users/{id}/award`

---

### `league-service` (port 8003)
**Owns**: leagues, seasons, matchups, battle feed, league WebSocket

| Router | Prefix | Key endpoints |
|---|---|---|
| leagues | `/leagues` | CRUD, join, leave, generate matchups, resolve matchups |
| seasons | `/seasons` | list, create, launch (creates rank leagues + assigns users) |
| battles | `/battles`, `/feed/battles` | active battles, battle detail, battle feed |
| websocket | `/ws/leagues/{id}` | live standings updates |

**DB tables**: `leagues`, `league_members`, `seasons`, `matchups`

**Cross-service calls**:
- `fetch_usernames(ids)` → user-service `/internal/users` (standing hydration)
- `award_user(user_id, xp, rp, reason)` → user-service `/internal/users/{id}/award`

**Matchup resolve flow**:
1. Compare `challenger_post.avg_rating` vs `opponent_post.avg_rating`
2. Winner gets +50 XP, +25 RP; Loser gets +10 XP, -10 RP
3. Standings refreshed (rank by points desc)
4. WebSocket broadcast: `{type: "standing_update", data: {standings}}`

---

### `ai-service` (port 8004)
**Owns**: swipe items, swipe actions, style profile, recommendations, and future vibe-conditioned scoring.

| Router | Prefix | Key endpoints |
|---|---|---|
| swipe | `/swipe` | feed, action (like/dislike/superlike/save), stats, seed (dev) |
| ai | `/ai` | style-profile, recommendations, image vibe-check, video vibe-check |

**DB tables**: `swipe_items`, `swipe_actions`

**Current algorithm**: Tag-intersection scoring (Jaccard similarity on style_tags).  
**Target direction**: Replace the placeholder with a style-aware model that scores whether an image/outfit is compatible with a requested app vibe. This is not a generic outfit compatibility model; see `AI_FEATURES.md`.
**Startup**: Auto-seeds 20 items if DB is empty (idempotent).

**Video vibe-check dev flow**: `/ai/video-vibe-check` accepts an outfit video, samples 3 middle frames, applies FASHN human-parser foreground masking with Gaussian-noise background for the visual classifier, and optionally asks a local VLM for one overall review against the requested vibe. See `docs/AI_VIDEO_REVIEW_PIPELINE.md`.

---

### `gateway` (port 8000)
**Nginx config**: `services/gateway/nginx.conf`

Rate limiting zones (external IPs only — localhost exempt for CI):
- `auth_limit`: 10 req/min (register, login)
- `api_limit`: 120 req/min (general)
- `upload_limit`: 20 req/min (POST /posts)
- `swipe_limit`: 60 req/min (swipe actions)

Security headers on every response: `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `X-XSS-Protection`, `Referrer-Policy`, `Permissions-Policy`.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11 |
| Framework | FastAPI 0.115 + Uvicorn |
| ORM | SQLAlchemy 2.0 (sync) |
| DB | SQLite (WAL mode) — one file per service |
| Auth | JWT (python-jose) · bcrypt passwords |
| HTTP client | httpx (sync, 3s timeout) |
| WebSocket | FastAPI native (Starlette) |
| Gateway | Nginx 1.27-alpine |
| Containers | Docker Compose |
| Lint | ruff 0.6.9 |
| Tests | pytest + httpx (integration, against live docker-compose) |
| Frontend | React Native + Expo (not covered in these docs) |

---

## Environment Variables

All services share these env vars (set via docker-compose or `.env`):

| Variable | Default | Required |
|---|---|---|
| `SECRET_KEY` | `vibe-dev-secret-…` | **Yes in prod** |
| `CORS_ORIGINS` | `*` | In prod: comma-separated origins |
| `DATABASE_URL` | `sqlite:///./service.db` | Per-service volume |
| `USER_SERVICE_URL` | `http://user-service:8001` | Inter-service |
| `CONTENT_SERVICE_URL` | `http://content-service:8002` | Inter-service |
| `LEAGUE_SERVICE_URL` | `http://league-service:8003` | Inter-service |

Copy `.env.example` → `.env` and fill in production values.  
Generate SECRET_KEY: `python3 -c "import secrets; print(secrets.token_hex(32))"`

---

## Directory Structure

```
WardrobeAware/
├── services/
│   ├── gateway/               nginx.conf
│   ├── user-service/
│   │   ├── main.py
│   │   ├── user_svc/
│   │   │   ├── config.py
│   │   │   ├── database.py    WAL mode, engine, SessionLocal
│   │   │   ├── core/
│   │   │   │   ├── auth.py    decode_token(), get_current_user_id()
│   │   │   │   ├── middleware.py  LoggingMiddleware, add_exception_handlers()
│   │   │   │   ├── xp.py      award_xp(), calculate_level()
│   │   │   │   ├── rank.py    get_rank_tier(), award_rank_points()
│   │   │   │   └── notifications.py  create_notification()
│   │   │   ├── models/        user.py, follow.py, notification.py
│   │   │   ├── routers/       auth, users, follows, notifications, internal, websocket
│   │   │   └── schemas/       user.py, follow.py, notification.py
│   │   └── Dockerfile
│   ├── content-service/       (same structure, content_svc/)
│   ├── league-service/        (same structure, league_svc/)
│   └── ai-service/            (same structure, ai_svc/)
├── tests/
│   ├── conftest.py            session-scoped fixtures (client, registered_user, second_user)
│   ├── test_gateway_routes.py smoke tests for all routes
│   ├── test_auth_flow.py      register → login → follow → unfollow
│   ├── test_battle_flow.py    season → league → matchup → XP
│   └── test_production.py     security headers, DB health, hydration, error shapes
├── scripts/                   sim_week.py, sim_seed_users.py, sim_create_season.py, etc.
├── docs/                      ARCHITECTURE.md, API_REFERENCE.md, DEMO_SCRIPT.md
├── docker-compose.yml
├── requirements-test.txt
├── pytest.ini
└── .env.example
```

---

## Known Limitations (non-blocking)

| Limitation | Impact | Fix when |
|---|---|---|
| SQLite single-writer | No horizontal scaling | Migrate to PostgreSQL |
| Sync httpx calls | Blocks worker during inter-service calls | Switch to async httpx + asyncio |
| No token refresh | JWT expires after 7 days | Add refresh token endpoint |
| No video transcoding | Raw upload stored as-is | Add FFmpeg pipeline |
| AI is rule-based | Low recommendation quality | Build vibe-conditioned scoring; see `AI_FEATURES.md` and `TASKS_AI.md` |
