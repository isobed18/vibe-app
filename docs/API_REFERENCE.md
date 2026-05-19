# Vibe API Reference

All requests go through the gateway at `http://localhost:8000`.
Swagger UI available at each service's `/docs` endpoint (direct port access).

**Auth:** Bearer token required for all endpoints except `/auth/register`, `/auth/login`, `/health`.

---

## user-service (via gateway → port 8001)

### Auth

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/register` | ❌ | Register new user → returns `{access_token, user}` |
| `POST` | `/auth/login` | ❌ | Login → returns `{access_token, user}` |
| `GET` | `/auth/me` | ✅ | Current user profile |
| `PATCH` | `/auth/me` | ✅ | Update bio / avatar_url |

### Users

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/users/me` | ✅ | Full profile with XP, level, rank |
| `GET` | `/users/me/xp` | ✅ | XP progress toward next level |
| `GET` | `/users/{id}/profile` | ✅ | Public profile + is_following |

### Follows

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/follows/{user_id}` | ✅ | Follow a user |
| `DELETE` | `/follows/{user_id}` | ✅ | Unfollow a user |
| `GET` | `/users/{user_id}/followers` | ✅ | Paginated followers list |
| `GET` | `/users/{user_id}/following` | ✅ | Paginated following list |

### Notifications

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/notifications` | ✅ | List notifications (`?unread_only=true`) |
| `PATCH` | `/notifications/{id}/read` | ✅ | Mark one notification read |
| `PATCH` | `/notifications/read-all` | ✅ | Mark all notifications read |

### WebSocket

| Method | Path | Auth | Description |
|---|---|---|---|
| `WS` | `/ws/notifications?token=JWT` | token | Real-time notification stream |

### Internal (service-to-service only, not via gateway)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/internal/users?ids=id1,id2` | ❌ | Batch username/profile lookup |
| `POST` | `/internal/users/{id}/award` | ❌ | Award XP + RP `{xp, rp, reason}` |

---

## content-service (via gateway → port 8002)

### Vibes

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/vibes` | ✅ | List all vibes |
| `GET` | `/vibes/current` | ✅ | Active vibe |
| `GET` | `/vibes/{id}` | ✅ | Vibe detail |
| `POST` | `/vibes` | ✅ (admin) | Create vibe |

### Posts

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/posts/feed` | ✅ | Feed (`?following=true`, `?vibe_id=`, `?page=`, `?limit=`) |
| `GET` | `/posts/mine` | ✅ | Current user's posts |
| `GET` | `/posts/{id}` | ✅ | Post detail with avg_rating |
| `POST` | `/posts` | ✅ | Upload post (multipart: `video` file + `caption`, `vibe_id`, `league_id`) |
| `PATCH` | `/posts/{id}/visibility` | ✅ | Change visibility (`?visibility=public/league/private`) |
| `DELETE` | `/posts/{id}` | ✅ | Delete post |

### Ratings

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/ratings` | ✅ | Rate a post `{post_id, score: 1-5}` |

---

## league-service (via gateway → port 8003)

### Seasons

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/seasons` | ✅ (admin) | Create season `{name, start_date, end_date}` |
| `GET` | `/seasons` | ✅ | List seasons |
| `GET` | `/seasons/active` | ✅ | Active season |
| `POST` | `/seasons/{id}/launch` | ✅ (admin) | Create rank leagues + assign users |
| `POST` | `/seasons/{id}/close` | ✅ (admin) | Distribute season rewards |

### Leagues

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/leagues` | ✅ | Create league `{name, description, league_type, max_members, season_id?}` |
| `GET` | `/leagues` | ✅ | List public leagues (`?search=`, `?my_leagues=true`) |
| `GET` | `/leagues/{id}` | ✅ | League detail with hydrated member usernames |
| `POST` | `/leagues/{id}/join` | ✅ | Join league (`?join_code=` for private) |
| `POST` | `/leagues/{id}/leave` | ✅ | Leave league |

### Matchups

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/leagues/{id}/matchups/generate` | ✅ (creator) | Generate matchups `?vibe_id=` |
| `GET` | `/leagues/{id}/matchups` | ✅ | List matchups (`?vibe_id=`) |
| `POST` | `/leagues/{id}/matchups/resolve` | ✅ (creator) | Resolve matchups, award XP/RP |

### Battles

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/battles/active` | ✅ | Active battles (leagues user is in) |
| `GET` | `/battles/{matchup_id}` | ✅ | Battle detail with post data |
| `GET` | `/feed/battles` | ✅ | Battle feed (paginated matchup cards) |

### WebSocket

| Method | Path | Auth | Description |
|---|---|---|---|
| `WS` | `/ws/leagues/{id}?token=JWT` | token | Live standings + battle events |

**WebSocket event types:**
```json
{"type": "standing_update", "data": {"league_id": "...", "standings": [...]}}
{"type": "rating_update",   "data": {"matchup_id": "...", "post_id": "...", "new_avg": 4.2}}
{"type": "matchup_resolved","data": {"matchup_id": "...", "winner_id": "...", "challenger_id": "...", "opponent_id": "..."}}
{"type": "pong"}
```

---

## ai-service (via gateway → port 8004)

### Swipe

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/swipe/feed` | ✅ | Swipe items feed (`?limit=`, `?category=`) |
| `POST` | `/swipe` | ✅ | Record swipe `{item_id, action: "like"/"dislike"/"super_like"}` |
| `GET` | `/swipe/stats` | ✅ | User's swipe statistics |
| `POST` | `/swipe/seed` | ✅ | Seed items (`?count=20`) |

### AI / Recommendations

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/ai/style-profile` | ✅ | User style profile from swipe history |
| `GET` | `/recommend` | ✅ | Personalized post recommendations |

---

## gateway

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | ❌ | Gateway health `{"status": "ok", "gateway": "nginx"}` |

---

## Common Schemas

### UserOut
```json
{
  "id": "uuid",
  "username": "string",
  "email": "string",
  "avatar_url": "string|null",
  "bio": "string|null",
  "xp": 0,
  "level": 1,
  "rank_tier": "iron|bronze|silver|gold|platinum|diamond",
  "rank_points": 0,
  "total_points": 0,
  "followers_count": 0,
  "following_count": 0,
  "is_admin": false,
  "created_at": "datetime"
}
```

### PostOut
```json
{
  "id": "uuid",
  "user_id": "uuid",
  "vibe_id": "uuid|null",
  "league_id": "uuid|null",
  "video_url": "/uploads/videos/...",
  "caption": "string",
  "avg_rating": 0.0,
  "rating_count": 0,
  "visibility": "public|league|private",
  "created_at": "datetime"
}
```

### LeagueDetailOut
```json
{
  "id": "uuid",
  "name": "string",
  "description": "string|null",
  "creator_id": "uuid",
  "league_type": "public|private",
  "rank_tier": "string|null",
  "is_rank_league": false,
  "member_count": 0,
  "members": [
    {
      "user_id": "uuid",
      "username": "string",       // hydrated from user-service
      "avatar_url": "string|null",
      "points": 0,
      "rank": 1,
      "wins": 0,
      "losses": 0,
      "rank_tier": "string|null"
    }
  ]
}
```

### MatchupOut
```json
{
  "id": "uuid",
  "league_id": "uuid",
  "vibe_id": "uuid",
  "challenger_id": "uuid",
  "challenger_username": "string",  // hydrated from user-service
  "opponent_id": "uuid",
  "opponent_username": "string",    // hydrated from user-service
  "winner_id": "uuid|null",
  "status": "pending|active|resolved",
  "created_at": "datetime",
  "resolved_at": "datetime|null"
}
```

---

## Swagger UI (local)

| Service | URL |
|---|---|
| user-service | http://localhost:8001/docs |
| content-service | http://localhost:8002/docs |
| league-service | http://localhost:8003/docs |
| ai-service | http://localhost:8004/docs |
