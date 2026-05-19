# Social Features — Task Backlog

> Updated: 2026-05-19  
> Format: `[priority] Task — service — estimated effort`  
> Priorities: 🔴 High · 🟡 Medium · 🟢 Low  
> Status: `[ ]` todo · `[~]` in progress · `[x]` done

---

## 🔴 High Priority

### Backend

- [ ] **Wire notifications on all trigger events** — user-service — 2h  
  `notify_new_follower()` helper exists in `core/notifications.py` but is not called from the follows router.  
  Also wire: `notify_matchup_resolved()` from league-service resolve endpoint.  
  _File_: `user_svc/routers/follows.py` · `league_svc/routers/leagues.py`

- [ ] **Season close → distribute rewards** — league-service — 3h  
  `POST /seasons/{id}/close` endpoint exists in router but does not call `distribute_season_rewards()`.  
  Wire the function from `league_svc/core/seasons.py`. Also broadcast a WS event.  
  _File_: `league_svc/routers/seasons.py`

- [ ] **Validate league membership on post create** — content-service — 1h  
  When `league_id` is provided in `POST /posts`, validate the user is a member via HTTP to league-service.  
  Currently skipped (see TODO comment in `content_svc/routers/posts.py` line 68).  
  _File_: `content_svc/routers/posts.py` · `content_svc/core/services.py`

- [ ] **Rating WS broadcast** — league-service / content-service — 2h  
  When a post that belongs to an active matchup is rated, broadcast a `rating_update` WS event to the league room.  
  content-service needs to call league-service to check if a post is in an active matchup, then trigger WS.  
  _File_: `content_svc/routers/ratings.py`

### Tests

- [ ] **Test: notification triggered after follow** — tests — 1h  
  Add to `test_auth_flow.py`: after following, assert notification appears in `/notifications`.

- [ ] **Test: season reward distribution** — tests — 1h  
  Add to `test_battle_flow.py`: close a season, assert XP distributed to members.

---

## 🟡 Medium Priority

### Backend

- [ ] **XP for gaining a follower** — user-service — 30min  
  In `follows.py` router, after creating follow, call `award_xp(following_id, 5, "new_follower")`.  
  _File_: `user_svc/routers/follows.py`

- [ ] **League post: assign matchup_post_id** — league-service — 2h  
  When a post is created for a league vibe, set `Matchup.challenger_post_id` or `opponent_post_id`.  
  Requires inter-service event: content-service notifies league-service of new post.  
  _File_: `league_svc/routers/leagues.py` · add `POST /internal/matchups/assign-post` endpoint

- [ ] **Pagination on followers/following** — user-service — 1h  
  `GET /users/{id}/followers` and `/following` currently return all users.  
  Add `skip` + `limit` query params.  
  _File_: `user_svc/routers/users.py`

- [ ] **Vibe active validation** — content-service — 30min  
  `GET /vibes/active` endpoint. Return current active vibe (start_at <= now <= end_at).  
  _File_: `content_svc/routers/vibes.py`

- [ ] **Post search/filter by vibe prompt keyword** — content-service — 1h  
  Add `GET /posts/feed?search=keyword` to filter by caption or vibe name.

- [ ] **Username hydration in battle feed** — league-service — 1h  
  `GET /feed/battles` and `GET /battles/active` return `challenger_id` and `opponent_id` as raw UUIDs.  
  Hydrate with usernames from user-service.  
  _File_: `league_svc/routers/battles.py`

### Security

- [ ] **Token refresh endpoint** — user-service — 2h  
  `POST /auth/refresh` with refresh token. Current tokens expire after 7 days with no refresh.  
  _File_: `user_svc/routers/auth.py`

- [ ] **Password strength validation** — user-service — 30min  
  Current: min 6 chars. Add: at least 1 uppercase + 1 digit requirement.  
  _File_: `user_svc/schemas/user.py`

- [ ] **Admin role** — user-service — 3h  
  JWT `role` claim: `user` vs `admin`. Season create/close requires admin.  
  Currently any authenticated user can create seasons.

### Frontend (React Native)

- [ ] **Battles tab** — vibe-app — 4h  
  `app/(tabs)/battles.tsx` — scrollable feed of matchup cards, 2 video thumbnails side by side, star rating buttons.

- [ ] **Following tab in feed** — vibe-app — 2h  
  `app/(tabs)/feed.tsx` — top tabs: "Discover" | "Following". Following tab calls `/posts/feed?following=true`.

- [ ] **League WebSocket** — vibe-app — 3h  
  Connect to `/ws/leagues/{id}` on league detail screen. Update standings in real-time on `standing_update` event.

- [ ] **Notification bell with badge** — vibe-app — 2h  
  Header bell icon, badge = `unread_count` from `/notifications`. Tapping opens notification list.

- [ ] **Rank badge on profile** — vibe-app — 1h  
  Show Iron/Bronze/Silver/Gold/Platinum/Diamond badge + XP progress bar on profile screen.

---

## 🟢 Low Priority

- [ ] **Post comments** — content-service — 5h  
  New model `Comment(post_id, user_id, text, created_at)`. Endpoints: list, create, delete.

- [ ] **Post likes** — content-service — 2h  
  Simple like/unlike toggle. `post_likes` table. Counter on `Post`.

- [ ] **Search users** — user-service — 1h  
  `GET /users/search?q=username` — fuzzy search by username.

- [ ] **Block users** — user-service — 3h  
  `POST /blocks/{user_id}`. Blocked users' posts hidden from feed.

- [ ] **Private accounts** — user-service — 3h  
  Follow request workflow for private accounts.

- [ ] **Leaderboard endpoint** — league-service — 1h  
  `GET /leagues/{id}/leaderboard` — top N members with rank change indicators.

- [ ] **Migrate SQLite → PostgreSQL** — all services — 1 day  
  Enables: multi-worker uvicorn, horizontal scaling, real concurrent writes.  
  Unblocks: `--workers 4`, connection pooling (PgBouncer), async SQLAlchemy.

---

## Done ✅

- [x] Register / Login / JWT
- [x] User profile (public + private)
- [x] Follow / Unfollow
- [x] Followers / Following lists
- [x] XP system (award, level calculation)
- [x] Rank tier (RP-based, 6 tiers)
- [x] In-app notifications (list, mark read)
- [x] WS notifications endpoint
- [x] Vibe system (create, list, active)
- [x] Post upload (video + thumbnail)
- [x] Rating (1-5 stars, avg_rating)
- [x] Post feed (discovery + following)
- [x] Username hydration in post feed
- [x] XP on post create (+10)
- [x] League CRUD (public/private)
- [x] League join/leave
- [x] League standings
- [x] Season create/launch
- [x] Rank leagues (auto-create on season launch)
- [x] Matchup generate/resolve
- [x] Battle feed (active matchups)
- [x] WS standings update on resolve
- [x] Username hydration in league standings
- [x] XP/RP award on matchup resolve
- [x] Production middleware (logging, error handler)
- [x] SQLite WAL mode
- [x] Rate limiting + security headers (nginx)
- [x] 46 integration tests
- [x] 20 production readiness tests
- [x] GitHub Actions CI (lint + tests)
