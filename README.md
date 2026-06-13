# Vibe — Social Fashion Leagues & AI Wardrobe Intelligence

> **CENG-442 Microservice Architecture — Final Project (Spring 2026)**
> Gazi University, Department of Computer Engineering
> **Team:** İshak Bedir Yorgancı (23118080033) · Yusuf Duman (22118080056)
> **Instructor:** Asst. Prof. Dr. Hüseyin Temuçin

**Public repository:** `https://github.com/isobed18/vibe-app` <!-- TODO: confirm final public URL -->

Vibe is a mobile-first social fashion platform that combines short-form outfit
sharing, community feedback, competitive 1‑v‑1 battles, and AI-assisted wardrobe
intelligence. It is built as **four independently deployable microservices**
behind a single Nginx API Gateway, with a React Native / Expo mobile client.

---

## 📸 Screenshots & Demo Videos

> **NOTE (for the team):** drop captures into `docs/screenshots/` and short clips
> into `docs/videos/` using the file names below. Every placeholder maps to a real
> screen/flow in the app. See [`docs/SCREENSHOT_GUIDE.md`](docs/SCREENSHOT_GUIDE.md)
> for exactly what to capture for each slot (and which slots feed the final report).

### Core product loop

| Feed & rating | Ranked battle (VS) | Wardrobe + AI | Outfit recommendations |
|---|---|---|---|
| ![Feed](docs/screenshots/report_6_1_feed.jpeg) | ![Battle](docs/screenshots/report_6_2_battle.jpeg) | ![Wardrobe](docs/screenshots/report_6_3_wardrobe.jpeg) | ![Recommendations](docs/screenshots/report_6_9_recommend_modes.jpeg) |

### Instant-feedback UX (a core focus of this project — see [below](#-instant-feedback-ux--ui))

| Match found (VS intro) | Badge unlock | Post → XP → badge montage | Notification feed |
|---|---|---|---|
| ![VS intro](docs/screenshots/report_6_8_vs_intro.jpeg) | ![Badge](docs/screenshots/feedback_badge.jpeg) | ![Montage](docs/screenshots/figure_6_6_feedback_montage.png) | ![Notifications](docs/screenshots/report_6_14_notifications.jpeg) |

### Competition & operations

| Rank panel (MMR) | Grafana metrics (4 services) | Style swipe | Wardrobe AI metadata |
|---|---|---|---|
| ![Rank](docs/screenshots/report_6_7_rank_panel.jpeg) | ![Grafana](docs/screenshots/report_6_12_grafana.png) | ![Swipe](docs/screenshots/report_6_11_swipe.jpeg) | ![Wardrobe AI](docs/screenshots/report_6_5_wardrobe_ai.jpeg) |

### Walkthrough videos (short clips, 10–25 s each)

- 🎬 **End-to-end demo** — `docs/videos/demo_full.mp4`
- 🎬 **Instant-feedback montage** (post → XP → badge, like burst, star burst, win/defeat, streak flame) — `docs/videos/instant_feedback.mp4`
- 🎬 **Ranked match-found → VS intro animation** — `docs/videos/ranked_match_found.mp4`
- 🎬 **Wardrobe upload → AI annotation → outfit recommendation** — `docs/videos/wardrobe_ai.mp4`
- 🎬 **Style swipe deck** (swipe right/left/down-to-save) — `docs/videos/swipe.mp4`

---

## 🏗️ System Architecture

```
                 React Native / Expo mobile client
                              │  HTTPS / WSS
                              ▼
           ┌──────────────  Nginx API Gateway  (:8000) ──────────────┐
           │  routing · rate limits · security headers · WS proxy     │
           │  blocks all /internal/ and AI callback routes            │
           └───────┬───────────┬───────────┬───────────┬─────────────┘
                   ▼           ▼           ▼           ▼
            user-service  content-svc  league-svc   ai-service
              (:8001)      (:8002)      (:8003)      (:8004)
            identity/     posts/feed/  leagues/      swipe/
            progression/  ratings/     ranked queue/ wardrobe AI/
            wardrobe own. comments     battles/WS    recommendations
                   │           │           │           │
              user.db     content.db   league.db     ai.db    ← DB-per-service (SQLite WAL)

        infra:  Redis (cache)   MinIO (media)   Prometheus + Grafana (opt-in)

                              Host ML Helper  (:8010)  ← heavy GPU inference
                              (Outfit Transformer, segmentation, VLM, try-on)
```

**Design principles**

- **Database-per-service** — each service owns its schema; no service reads
  another's tables. Cross-service references are plain string IDs; extra data is
  fetched through internal HTTP APIs.
- **Gateway is the only public surface** — internal/callback routes are blocked
  at the edge; the mobile app never talks to a service hostname directly.
- **Graceful degradation** — profile hydration, XP/notification side effects and
  AI calls can fail without rolling back the primary user action.
- **Heavy AI is offloaded** to a host-side ML helper, keeping service containers
  light and Docker-friendly while still demonstrating real model inference.
- **Selective horizontal scale** — `ai-service` is stateless per request and can
  run as N replicas behind the gateway (`docker-compose.scale.yml`), with Redis
  as a shared recommendation cache.

See [`MICROSERVICES.md`](MICROSERVICES.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
for the full topology, and [`docs/final/CENG442_Sub2_Implementation_Report.pdf`](docs/final/CENG442_Sub2_Implementation_Report.pdf)
for the graded report.

### Services

| Service | Port | Owns | Key responsibilities |
|---|---|---|---|
| **gateway** (Nginx) | 8000 | — | Routing, rate limits, security headers, WS proxy, internal-route blocking |
| **user-service** | 8001 | `user.db` | Auth (JWT), profiles, follows, notifications, XP/level, **rank/MMR**, streaks, wardrobe ownership |
| **content-service** | 8002 | `content.db` | Posts, weekly/freestyle vibes, feed, likes, comments, **anonymous** star ratings, media |
| **league-service** | 8003 | `league.db` | Leagues, seasons, ranked queue, matchups, **dual-approval battles**, decline/requeue, WebSocket |
| **ai-service** | 8004 | `ai.db` | Style swipe, style profile, wardrobe AI, **Outfit Transformer** scoring & recommendations, vibe-check |
| redis | — | cache | Cache-aside for recommendation results (shared across `ai-service` replicas) |
| minio | 9000/9001 | media | Original + processed wardrobe images, outside the relational DBs |
| prometheus / grafana | 9090 / 3001 | metrics | Opt-in observability profile (`--profile observability`) |
| Host ML Helper | 8010 | model runtime | Outfit Transformer, clothing segmentation, VLM annotation, virtual try-on |

---

## 🤖 AI & Wardrobe Intelligence

The wardrobe engine is built around the **Outfit Transformer** (Polyvore-trained,
CLIP-based). Three recommendation modes:

| Mode | Endpoint | Model task | Seeds |
|---|---|---|---|
| **Dolaptan kombin** (build from closet) | `GET /ai/wardrobe/recommend` | Compatibility (CP) | 0..N pinned items |
| **Dolaptan tamamla** (complete from closet) | `GET /ai/wardrobe/recommend/complete` | Complementary item retrieval (CIR) | 1..N items |
| **Polyvore katalog** (catalog suggestions) | `GET /ai/wardrobe/recommend/polyvore` | CIR + KNN | 1..N items |

**Taxonomy-aware retrieval:** without an explicit target category, the Polyvore
catalog is queried **once per taxonomy slot** (tops / bottoms / outerwear / shoes /
bags / accessories / all-body), skipping the classes the seed items already cover.
Results are grouped per missing class, so one dominant class can never monopolize
the top‑K. The final composed score blends OT compatibility with slot completeness,
style tags, gender filtering and color harmony.

Other AI features: **style swipe deck** (taste profile), **wardrobe item
annotation** (FashionCLIP category + VLM name/style tags), **clothing
segmentation preview**, **virtual try-on**, and **vibe-check** video analysis.

![Recommendation modes](docs/screenshots/report_6_9_recommend_modes_3.jpeg)
<!-- TODO: capture the wardrobe recommendation modal showing per-category shelves -->

---

## ✨ Instant-feedback UX / UI

Instant feedback is a deliberate, first-class part of Vibe — every meaningful
action gets an immediate, layered response (animation + haptics + sound). It is
implemented as a **global celebration queue** (`vibe-app/src/context/CelebrationContext.tsx`)
so multiple rewards from one action (e.g. *post shared → +XP → badge unlocked*)
play back-to-back without overlapping.

| Moment | Trigger | Feedback |
|---|---|---|
| **Outfit shared** | create a post | confetti + success check, success chime |
| **+XP** | engagement reward returned on post | XP star burst, light chime |
| **Level up** | level threshold crossed | level-up burst + confetti |
| **Badge unlocked** | achievement satisfied (live + on post) | badge-unlock lottie + confetti |
| **Star rating** | rate a post 1–5★ | **N big stars cascade in** with a light-effect burst behind each |
| **Like** | tap like | heart burst **on the like button** (non-blocking) |
| **Streak** | post streak milestone / streak saved | animated flame; profile shows a *static* flame frame |
| **Battle win / defeat** | matchup resolves (live WebSocket) | trophy + fireworks / defeat animation |
| **Match found** | ranked opponent matched (live) | full-screen **VS intro**: animated rank rings (profile photo inside) + versus lottie shrinking into place |

Supporting details:
- **Sounds:** short synthesized WAV chimes in `vibe-app/assets/sounds/` (success, xp,
  badge, win, defeat, like, star, streak), played via `expo-audio`; failures are
  swallowed (sound is decoration, never a dependency).
- **Animations:** Lottie files in `vibe-app/assets/lottie/` (confetti, fireworks,
  star light-effect, rank tiers 1–8, streak flames, versus, etc.).
- **Haptics:** every celebration pairs with an `expo-haptics` impact/notification.
- **Dedupe:** the same moment reported twice (e.g. badge unlock from both the post
  response and a live notification) is collapsed within a 15 s window.
- **Ratings are fully anonymous:** no one — not even the post owner — can see who
  rated, and **no rating notification is ever sent** (the rater alone knows). Likes
  and comments notify the owner (in-app + push) off the request path so they never
  add latency. You also **cannot rate a battle you are in** (either side).

🎬 See `docs/videos/instant_feedback.mp4` and the screenshots in the gallery above.

---

## 🏆 Ranked battles & MMR

- **This week's vibe = global ranked.** Posting in ranked mode enters the weekly
  global ladder; normal posts earn XP from engagement but never RP.
- **Queued visibility:** a ranked post stays hidden until an opponent is matched —
  it never leaks into public feeds early, and once matched its visibility is locked.
- **Dual approval:** a matched VS is `pending` until **both** players approve.
  Until then neither side sees the other's video and both may swap their own.
- **Decline = MMR-style dodge penalty:** the innocent side is auto re-queued with the
  same post; the decliner's post is withdrawn; repeated declines carry an
  **escalating** RP penalty that decays after a clean streak.
- **8 rank tiers** (Iron → Grandmaster) with **promotion matches** that prefer a
  higher-RP opponent, plus a post-promotion demotion shield.
- **You can never rate a battle you're in** (neither your side nor the opponent's).

Normal post visibility: **public / followers-only / private**, changeable later —
except ranked posts, whose status is immutable.

---

## 🚀 Quick start

### Prerequisites
- Docker Desktop (Compose v2)
- Node.js 20+ and the Expo CLI (`npm i -g expo`)
- Python 3.11+ (only for the host ML helper / tests)
- Git LFS (`git lfs install`) — model weights are stored via LFS

### 1. Backend (microservices)
```bash
cp .env.example .env          # configure secrets
docker compose up -d --build  # gateway + 4 services + redis + minio
curl http://localhost:8000/health
```

Optional monitoring stack:
```bash
docker compose --profile observability up -d   # Prometheus :9090, Grafana :3001
```

Scale the AI service horizontally:
```bash
docker compose -f docker-compose.yml -f docker-compose.scale.yml up -d --scale ai-service=3
```

### 2. Host ML helper (for AI features — Outfit Transformer, segmentation, try-on)
```bash
python scripts/ml_backend.py --host 0.0.0.0 --port 8010
```
> Requires the Outfit Transformer repo + checkpoints and model weights — see
> [Models & weights](#-models--weights). The app degrades gracefully (fallback
> recommendations / pending wardrobe items) when the helper is offline.

### 3. Mobile client
```bash
cd vibe-app
npm install
npx expo start          # press w for web, or scan the QR with Expo Go
```

### 4. (Optional) Seed demo data for a clean presentation
```bash
python scripts/seed_presentation_demo.py    # users with varied ranks/levels/streaks
```

---

## 📦 Models & weights

Model weights used at runtime are tracked with **Git LFS** (`.gitattributes`):

| File | Used by | Source |
|---|---|---|
| `models/model_epoch_15.pth` | wardrobe embedder | trained in this repo (`pipeline/`) |
| `models/fclip_category_classifier.pth` | wardrobe category classifier | trained in this repo |
| `models/*/best_model.pt` | item-set / style-fit experiments | trained in this repo |

After cloning, pull the weights:
```bash
git lfs install && git lfs pull
```

**External models (not committed — download separately):**
- **Outfit Transformer** — clone `outfit-transformer/` and place its CP/CIR
  checkpoints (`compatibility_clip_best.pth`, `complementary_clip_best.pth`).
  Repo: <https://github.com/owj0421/outfit-transformer>
- **SAM 2.1 / YOLO-World / SegFormer / FashionCLIP / Qwen-VL** — auto-downloaded
  on first use by the host ML helper, or fetched from their official sources.

> If you only want to read/grade the system, the weights are not required — the
> backend services and mobile client run without the host ML helper (AI features
> fall back gracefully).

---

## 🗂️ Repository structure

```
services/            # The four microservices + Nginx gateway (the product backend)
  ├── gateway/       #   Nginx config (routing, rate limits, security, WS, internal block)
  ├── user-service/  #   auth, profiles, follows, notifications, XP/rank/MMR, wardrobe ownership
  ├── content-service/ # posts, feed, vibes, ratings, likes, comments
  ├── league-service/  # leagues, ranked queue, dual-approval battles, WebSocket
  └── ai-service/    #   swipe, wardrobe AI, Outfit Transformer recommendations, vibe-check
vibe-app/            # React Native / Expo mobile client
  ├── app/           #   expo-router screens (feed, battles, upload, wardrobe, swipe, profile…)
  └── src/           #   contexts (Celebration, Notifications, Auth), components, services/api
scripts/             # Host ML helper (ml_backend.py), Polyvore ingest, demo seeders
pipeline/            # AI training/inference pipeline (vibe-check + model training; runtime dep)
models/              # Trained model weights (Git LFS)
infra/               # Observability (Prometheus + Grafana) config
docs/                # Architecture notes, the final report, screenshots & videos
tests/               # pytest suites (unit + Docker integration)
docker-compose.yml   # Full local stack
docker-compose.scale.yml  # AI-service horizontal scale override
```

---

## ✅ Tests

```bash
# Unit tests (offline — no Docker needed)
python -m pytest tests/test_wardrobe_ranking.py tests/test_taxonomy_recommendations.py tests/test_post_streak.py -q

# Integration tests (requires: docker compose up -d)
python -m pytest tests/test_gateway_routes.py tests/test_battle_flow.py -q
```

---

## 📄 License

See [`LICENSE`](LICENSE). Built for CENG-442 (Gazi University). Third-party models
and the Polyvore dataset are subject to their own licenses.
