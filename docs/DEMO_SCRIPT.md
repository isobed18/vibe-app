# Vibe — CENG-442 Demo Script

## Pre-Demo Checklist

- [ ] Docker Desktop running
- [ ] All 5 services healthy (`docker-compose ps`)
- [ ] Mobile hotspot or local network confirmed (phone + laptop on same network)
- [ ] `vibe-app/src/constants/config.ts` → `API_URL` points to your machine's IP
- [ ] Expo Go installed on demo phone / emulator running

---

## Setup (5 min before presentation)

```bash
# 1. Start all services (from project root)
cd C:\Users\ishak\WardrobeAware
docker-compose up -d

# 2. Verify all healthy
curl http://localhost:8000/health

# 3. Run quick sim to populate data
python scripts/sim_week_http.py --users 8

# 4. Start Expo frontend
cd vibe-app
npx expo start --tunnel   # --tunnel if on hotspot, remove if LAN

# 5. Scan QR code with Expo Go or press 'a' for Android emulator
```

---

## Demo Flow (10-12 min)

### 1. Architecture Overview (2 min)
- Show `docs/ARCHITECTURE.md` diagram
- Point out: 5 services, Nginx gateway, inter-service HTTP
- Emphasize: each service has its own SQLite DB

### 2. Registration & Login (1 min)
```
Action: Open app → Register new account
Show:   POST /auth/register 201
        JWT token returned, stored in SecureStore
```

### 3. Discover & Swipe (1 min)
```
Action: Swipe tab → Like/Dislike outfit items
Show:   GET /swipe/feed → ai-service
        POST /swipe → records preference
        GET /ai/style-profile → style analysis
```

### 4. Post Upload (2 min)
```
Action: + button → Select video → Add caption → Post
Show:   POST /posts (multipart video upload)
        content-service stores file, returns post with video_url
```

### 5. Community Rating (1 min)
```
Action: Feed tab → Open a post → Give 5 stars
Show:   POST /ratings {post_id, score: 5}
        avg_rating updates in real-time on league standings (WS)
```

### 6. Leagues & Battles (3 min)
```
Action: Leagues tab → View your rank league → See live standings
Show:   WebSocket connection active (green dot)
        GET /leagues/{id} → member list with usernames (hydrated!)
        WS /ws/leagues/{id} → standing_update event on rating

Action: Battles tab → See active matchups (2 videos side by side)
Show:   GET /feed/battles → battle cards
        Rate each post → league points update live
```

### 7. Profile & XP (1 min)
```
Action: Profile tab → Show XP bar, level, rank badge
Show:   GET /users/me → xp, level, rank_tier, rank_points
        Iron 🔩 / Bronze 🥉 / Silver 🥈 / Gold 🥇 / Platinum 💎 / Diamond 👑
```

### 8. Matchup Resolve (1 min — terminal demo)
```bash
# Resolve all matchups (triggers XP/RP award via inter-service call)
curl -X POST "http://localhost:8003/leagues/{LEAGUE_ID}/matchups/resolve?vibe_id={VIBE_ID}" \
  -H "Authorization: Bearer {ADMIN_TOKEN}"

# Verify XP updated on user-service
curl http://localhost:8001/users/me -H "Authorization: Bearer {TOKEN}"
```

---

## Key Talking Points

### Microservice Independence
> "Each service is a separate Python process with its own database.
> If content-service crashes, users can still login and view leagues."

### Cross-Service Communication
> "When a battle resolves, league-service makes two HTTP calls:
> one to content-service for the post ratings,
> one to user-service to award XP and rank points.
> We use a graceful fallback — if user-service is temporarily down,
> the matchup still resolves and XP is retried on next call."

### Nginx Routing
> "All 30+ API endpoints are routed by a single Nginx config.
> The routing order matters — /feed/battles must appear before the generic /feed rule
> because Nginx uses first-match-wins for regex locations."

### JWT Across Services
> "We use a shared JWT secret so every service can validate tokens locally.
> No round-trip to user-service needed for auth — saves latency on every request."

### WebSocket Real-Time
> "The league standings update live. When any user rates a battle post,
> league-service broadcasts a standing_update event to all connected clients
> in that league room."

---

## Fallback if Demo Breaks

```bash
# Quick reset
docker-compose restart

# Check logs
docker-compose logs -f user-service
docker-compose logs -f league-service

# Re-seed data
python scripts/sim_week_http.py --users 5
```

---

## Architecture Slide Content

**Title:** Vibe — Social Fashion Battle Platform  
**Subtitle:** Microservice Architecture (CENG-442)

**Diagram elements to highlight:**
1. Client → Gateway (single entry point)
2. 4 domain services with isolated DBs
3. Inter-service arrows (league→user, league→content)
4. WebSocket paths (league rooms, notification stream)
5. Shared JWT secret across services

**SOLID/Patterns to mention:**
- **Single Responsibility:** Each service owns exactly one domain
- **API Gateway Pattern:** Nginx as the single public interface
- **Strangler Fig:** Monolith was decomposed service by service
- **Circuit Breaker (simplified):** `fetch_usernames` degrades to user_id on failure
