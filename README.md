# Vibe — Fashion Battle Social Platform

**CENG-442 Microservice-Based Application Development — Final Project**

Vibe is a social fashion platform where users post outfit videos, receive community star ratings, and compete in weekly 1v1 "battle" leagues. The project demonstrates a production-grade microservice architecture with an AI-powered styling engine.

---

## Architecture at a Glance

```
React Native App (Expo)
        │ HTTP/REST
        ▼
┌─── Nginx Gateway :8000 ──────────────────────────────┐
│  /auth, /users, /notifications  → user-service:8001  │
│  /posts, /ratings, /vibes       → content-service:8002│
│  /leagues, /battles, /seasons   → league-service:8003 │
│  /swipe, /ai                    → ai-service:8004     │
└──────────────────────────────────────────────────────┘
        │ Internal Docker network (not exposed)
        ├── user-service:8001    (auth, profiles, rank, XP, push)
        ├── content-service:8002 (posts, ratings, likes, comments)
        ├── league-service:8003  (leagues, matchups, ranked queue)
        └── ai-service:8004      (wardrobe ML, swipe, vibe check)
```

Each service has its own SQLite database and communicates via HTTP on the internal Docker network. The gateway is the **only** exposed surface.

---

## Services

| Service | Port | Responsibility |
|---|---|---|
| **gateway** | 8000 | Nginx reverse proxy, TLS termination, security headers |
| **user-service** | 8001 | Auth (JWT), profiles, XP/level, rank points, push tokens, notifications |
| **content-service** | 8002 | Posts, ratings (1–5★), likes, comments, vibe CRUD |
| **league-service** | 8003 | Leagues, matchups, ranked queue, ELO resolution, seasons |
| **ai-service** | 8004 | Wardrobe ML (FashionSigLIP), swipe/style engine, vibe-check VLM |

---

## Key Features

### Social Platform
- **Outfit video posts** with weekly vibe themes (e.g. "Dark Academia", "Streetwear")
- **5-star community rating** — each viewer rates 1–5 stars
- **1v1 Battle Feed** — side-by-side video matchups, community votes determine the winner
- **Ranked Queue** — any public post auto-enters the ranked matchmaking queue
- **ELO rank system** — rating-weighted rank points; 5★ wins are worth more than 1★ wins
- **Leagues** — public/private groups with their own matchup brackets
- **Seasons** — timed rank resets with tier-based rank leagues
- **Follow system** with following-only feed
- **Likes & Comments** on posts
- **Notifications** — in-app DB + Expo push notifications

### AI & Wardrobe
- **Wardrobe tab** — add clothing items, get AI outfit suggestions
- **FashionSigLIP** embeddings (768d) for visual style understanding
- **Style swipe engine** — swipe left/right on outfits to build a taste profile
- **Vibe check** — submit an outfit image/video for vibe compatibility scoring

### Mobile App (React Native / Expo)
- Dark-mode native UI
- Haptic feedback on ratings, uploads, and match events
- Animated winner badge (pulsing), match-found banner (slide-in from top)
- Auto-polling battle feed when waiting for a ranked match
- Expo push notification registration on login

---

## Quick Start

### Prerequisites
- Docker Desktop (with Compose)
- Node.js 20+ (for Expo)
- Python 3.11+ (for tests)

### 1. Start all backend services

```bash
docker compose up -d --build
```

Wait ~30s for health checks. Verify:

```bash
curl http://localhost:8000/health  # → {"status":"ok","gateway":"nginx"}
```

### 2. Start the mobile app

```bash
cd vibe-app
npm install
npx expo start
```

Scan the QR code with Expo Go (iOS/Android) or press `w` for browser.

> **Note:** On a physical device, update `API_URL` in `vibe-app/src/constants/config.ts` to your machine's LAN IP (e.g. `http://192.168.1.x:8000`).

### 3. Run integration tests

```bash
pip install -r requirements-test.txt
docker compose up -d
pytest tests/ -v --tb=short
```

---

## Development (Local GPU / AI service)

The AI service requires PyTorch + GPU for model inference. Run it locally while keeping other services in Docker:

```bash
# Start only backend services (ai-service is a no-op busybox placeholder)
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d

# Start ai-service locally with GPU
cd services/ai-service
$env:SECRET_KEY = "vibe-dev-secret-change-in-production-32chars-min"
$env:RAW_STYLE_DIR = "C:\path\to\data\raw"
uvicorn main:app --port 8004 --reload
```

---

## API Reference

All endpoints are accessed via the gateway at `http://localhost:8000`.

### Auth
| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Register new user |
| POST | `/auth/login` | Login, receive JWT |
| GET | `/auth/me` | Get current user profile |
| PATCH | `/auth/me` | Update bio / avatar |
| POST | `/auth/push-token` | Register Expo push token |

### Posts & Feed
| Method | Path | Description |
|---|---|---|
| GET | `/posts/feed` | Public/following/league feed with pagination |
| GET | `/posts/mine` | Current user's posts |
| POST | `/posts` | Create post (multipart: video, thumbnail, vibe_id) |
| DELETE | `/posts/{id}` | Soft-delete own post |
| POST | `/ratings` | Rate a post 1–5 stars |
| POST | `/posts/{id}/like` | Toggle like |
| GET | `/posts/{id}/comments` | List comments |
| POST | `/posts/{id}/comments` | Add comment |

### Battles & Leagues
| Method | Path | Description |
|---|---|---|
| GET | `/feed/battles` | Battle feed (active matchups with posts) |
| GET | `/battles/active` | Active battles for current user |
| GET | `/battles/ranked/status` | Ranked queue status |
| POST | `/battles/ranked/enter` | Manually enter ranked queue |
| GET | `/leagues` | List leagues |
| POST | `/leagues` | Create league |
| POST | `/leagues/{id}/join` | Join a league |
| GET | `/leagues/{id}/matchups` | List matchups in a league |

### Wardrobe & AI
| Method | Path | Description |
|---|---|---|
| GET | `/ai/wardrobe/items` | List wardrobe items |
| POST | `/ai/wardrobe/items` | Add item (photo upload, ML processing) |
| DELETE | `/ai/wardrobe/items/{id}` | Remove item |
| GET | `/ai/wardrobe/suggest` | AI outfit suggestions |
| GET | `/ai/wardrobe/complete` | Complete outfit from one item |
| POST | `/ai/wardrobe/react` | Save / reject an outfit suggestion |
| GET | `/swipe/feed` | Swipe feed for style signals |
| POST | `/swipe/` | Record swipe (like/dislike) |

### Notifications
| Method | Path | Description |
|---|---|---|
| GET | `/notifications` | List notifications |
| PATCH | `/notifications/{id}/read` | Mark as read |
| PATCH | `/notifications/read-all` | Mark all as read |

---

## Ranked Battle System (ELO)

Each post automatically enters the ranked matchmaking queue. When two users post for the same active vibe with similar rank points (within ±300 RP), a battle is created.

**ELO Formula:**
```
expected = 1 / (1 + 10^((opponent_rp - player_rp) / 400))
actual   = avg_star_rating / 5.0
rp_delta = K × (actual - expected)
```

**K-factors by tier:**
| Tier | K |
|---|---|
| Iron / Bronze | 32 |
| Silver / Gold | 24 |
| Platinum / Diamond | 16 |

**Rank tiers:** Iron (0) → Bronze (400) → Silver (800) → Gold (1200) → Platinum (1600) → Diamond (2000+) RP

---

## Microservice Design Principles

- **Single Responsibility**: Each service owns one bounded context (users, content, leagues, AI)
- **API Gateway pattern**: All traffic flows through Nginx; internal endpoints (`/internal/*`) are never exposed
- **Internal communication**: Synchronous HTTP (httpx) for data fetching; fire-and-forget for side effects (XP awards, push notifications)
- **Independent databases**: Each service has its own SQLite DB; no shared schema or direct DB joins across services
- **Health checks**: All services expose `/health` with DB status + upstream reachability; Docker health checks gate gateway startup
- **Security headers**: Gateway adds `X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`, `Referrer-Policy` to every response
- **Background workers**: League-service runs a background task to expire stale ranked queue entries every 5 minutes
- **Graceful degradation**: Cross-service calls are fire-and-forget; service failures don't cascade to the caller

---

## CI/CD

GitHub Actions pipeline (`.github/workflows/ci.yml`):

1. **Lint** — `ruff check` on all Python service code
2. **Integration tests** — `docker compose up --build`, wait for health, run full test suite
3. Tests cover: auth flow, battle/league flow, post-to-matchup linking, production readiness checks, security headers, ELO award endpoints

---

## Project Structure

```
WardrobeAware/
├── services/
│   ├── gateway/             # Nginx config
│   ├── user-service/        # FastAPI: auth, users, rank, notifications
│   ├── content-service/     # FastAPI: posts, ratings, likes, comments
│   ├── league-service/      # FastAPI: leagues, matchups, seasons, ELO
│   └── ai-service/          # FastAPI: wardrobe ML, swipe, vibe-check
├── vibe-app/                # React Native (Expo Router)
├── tests/                   # Integration tests (pytest + httpx)
├── pipeline/                # AI data pipeline (scraping, training)
├── models/                  # Trained model weights
├── data/                    # Raw style dataset, wardrobe uploads
├── scripts/                 # Seed scripts, utilities
├── docs/                    # Architecture, API, demo docs
├── docker-compose.yml       # Production-style compose
├── docker-compose.local.yml # Local dev override (GPU ai-service)
└── requirements-test.txt    # Test dependencies
```

---

## License

Academic project — CENG-442, 2025–2026.
