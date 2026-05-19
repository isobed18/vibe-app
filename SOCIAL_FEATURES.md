# Vibe App — Social Features Guide

> Deep-dive into the social system. Read `PROJECT_OVERVIEW.md` first.

---

## Feature Status

| Feature | Status | Service | Notes |
|---|---|---|---|
| Register / Login | ✅ Done | user-service | JWT, bcrypt, 7-day token |
| User profile (public) | ✅ Done | user-service | avatar, rank_tier, XP, followers |
| Follow / Unfollow | ✅ Done | user-service | UniqueConstraint, count denorm |
| Followers / Following list | ✅ Done | user-service | paginated |
| XP system | ✅ Done | user-service | award_xp(), calculate_level() |
| Level (1-10) | ✅ Done | user-service | threshold table in core/xp.py |
| Rank tier (Iron→Diamond) | ✅ Done | user-service | RP-based, 6 tiers |
| Notifications (in-app) | ✅ Done | user-service | list, mark read, unread count |
| WS notifications | ✅ Done | user-service | /ws/notifications?token=JWT |
| Vibe (weekly challenge) | ✅ Done | content-service | prompt, emoji, start/end |
| Post (video upload) | ✅ Done | content-service | multipart, S3-ready storage |
| Rating (1-5 stars) | ✅ Done | content-service | avg_rating, rating_count |
| Post feed (discovery) | ✅ Done | content-service | excludes own + rated |
| Post feed (following) | ✅ Done | content-service | fetches followed IDs from user-svc |
| Username hydration in feed | ✅ Done | content-service | batch calls user-svc internal API |
| XP on post create | ✅ Done | content-service | +10 XP fire-and-forget |
| League (public/private) | ✅ Done | league-service | join_code for private |
| League join/leave | ✅ Done | league-service | max_members enforced |
| League standings | ✅ Done | league-service | points desc, rank, wins, losses |
| Season | ✅ Done | league-service | create, launch, rank leagues |
| Rank leagues (auto) | ✅ Done | league-service | 6 tiers, assigned at season launch |
| Matchup generation | ✅ Done | league-service | shuffle members, pair up |
| Matchup resolve | ✅ Done | league-service | avg_rating winner, XP/RP awarded |
| Battle feed | ✅ Done | league-service | active matchups for user's leagues |
| WS standings update | ✅ Done | league-service | broadcast on resolve |
| Username hydration in leagues | ✅ Done | league-service | batch calls user-svc |
| Season reward distribution | ⚠️ Partial | league-service | endpoint exists, not wired to close |
| Post notifications (new follower, etc.) | ⚠️ Partial | user-service | helper exists, not all events trigger it |
| League member XP in standings | ⚠️ Missing | league-service | xp_earned shown but not summed |
| Comment system | ❌ Not started | — | Out of current scope |
| Likes on posts | ❌ Not started | — | Out of current scope |

---

## Data Flow: Post → Rating → Matchup Resolve

```
User uploads video
  │ POST /posts (multipart)
  │ content-service saves Post → awards +10 XP to user-service
  ▼
Vibe window closes
  │ League creator calls POST /leagues/{id}/matchups/generate?vibe_id=X
  │ league-service pairs members randomly → creates Matchup rows
  ▼
Community rates posts
  │ POST /ratings {post_id, score: 1-5}
  │ content-service updates Post.avg_rating, Post.rating_count
  │ (Optional: WS event rating_update if matchup post)
  ▼
Creator resolves
  │ POST /leagues/{id}/matchups/resolve?vibe_id=X
  │ league-service: compare avg_ratings → set winner_id
  │ → award_user(winner, xp=50, rp=25)
  │ → award_user(loser,  xp=10, rp=-10)
  │ → refresh_league_ranks() → WebSocket broadcast
  ▼
Frontend: standings update live via WS
```

---

## Cross-Service Call Map

```
content-service ──► user-service /internal/users?ids=...        (username hydration)
content-service ──► user-service /users/{id}/following           (following feed)
content-service ──► user-service /internal/users/{id}/award     (XP on post create)

league-service  ──► user-service /internal/users?ids=...        (standings hydration)
league-service  ──► user-service /internal/users/{id}/award     (matchup XP/RP)
league-service  ──► content-service /posts/{id}                  (battle feed post data)
```

All calls use `httpx` with 3s timeout. Failures are logged as `WARNING` and the caller returns a graceful fallback (empty dict or empty list).

---

## Internal API (user-service)

These endpoints have **no authentication** — they are only reachable inside the Docker network:

```
GET  /internal/users?ids=id1,id2,id3
     → {user_id: {id, username, avatar_url, rank_tier}}

POST /internal/users/{user_id}/award
     Body: {xp: int, rp: int, reason: str}
     → {user_id, new_xp, new_level, new_rank_points, new_rank_tier}
```

The gateway **does not expose** `/internal/*` routes. They are only callable service-to-service.

---

## WebSocket Events

### `/ws/leagues/{league_id}` (league-service)

Authenticate: send JWT as `?token=` query param.

Incoming events (server → client):
```json
{"type": "standing_update", "data": {"league_id": "...", "standings": [...]}}
{"type": "rating_update",   "data": {"matchup_id": "...", "post_id": "...", "new_avg": 4.2}}
{"type": "matchup_resolved","data": {"matchup_id": "...", "winner_id": "..."}}
```

### `/ws/notifications` (user-service)

Authenticate: send JWT as `?token=` query param.

Incoming events (server → client):
```json
{"type": "notification", "data": {"id": "...", "title": "...", "body": "...", "type": "new_follower"}}
{"type": "welcome",      "data": {"user_id": "..."}}
```

---

## Notification Types

| type | Trigger | Detail |
|---|---|---|
| `new_follower` | User A follows User B | `related_id = follower.user_id` |
| `matchup_resolved` | Matchup resolve | `related_id = matchup.id` |
| `season_reward` | Season close | `related_id = season.id` |
| `battle_update` | Rating on a matchup post | `related_id = matchup.id` |

---

## XP / Level / Rank Reference

**Level thresholds**:
```
Lv1→2:  100 XP    Lv2→3:  250 XP    Lv3→4:   500 XP
Lv4→5: 1000 XP    Lv5→6: 2000 XP    Lv6→7:  3500 XP
Lv7→8: 5500 XP    Lv8→9: 8000 XP    Lv9→10: 12000 XP
```

**Rank tier thresholds**:
```
Iron     0–399 RP
Bronze   400–799 RP
Silver   800–1199 RP
Gold     1200–1599 RP
Platinum 1600–1999 RP
Diamond  2000+ RP
```

**XP / RP events**:
```
post_create      +10 XP,   0 RP
matchup_win      +50 XP, +25 RP
matchup_loss     +10 XP, -10 RP  (floor: 0)
matchup_draw     +15 XP,  +5 RP
new_follower      +5 XP,   0 RP  (TODO: not yet wired)
```

---

## Auth Flow

```
POST /auth/register → 201 {access_token, user: {id, username, xp, level, ...}}
POST /auth/login    → 200 {access_token, user: {...}}
GET  /auth/me       → 200 {id, username, email, ...}

All protected endpoints: Authorization: Bearer <JWT>
JWT payload: {sub: user_id, exp: now+7days}
```

Password requirements: minimum 6 characters (pydantic validator in schemas/user.py).
