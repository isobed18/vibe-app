# Changelog

All notable changes to the Vibe project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased] — Battle System, ELO Ranking, Push Notifications

### Added

#### Battle Auto-Matching
- `POST /internal/ranked/enter` in league-service — internal endpoint called automatically after every public post
- Content-service now calls ranked queue entry after every post creation (fire-and-forget); no more manual queue entry required
- Ranked queue deduplication: checks for existing entries and active matchups before adding
- RANKED_GLOBAL league auto-created when first match is made
- Both players auto-added as league members on match

#### ELO-Weighted Rank Points
- Replaced flat +25/-10 RP with ELO formula: `delta = K × (actual_score − expected_score)`
- `actual_score = avg_star_rating / 5.0` — higher-rated wins earn more RP
- K-factor by tier: Iron/Bronze=32, Silver/Gold=24, Platinum/Diamond=16
- Win floor: +5 RP minimum; cap: +60 RP maximum
- Loss floor: -3 RP minimum; cap: -40 RP maximum
- Winner and loser both receive push notification with their RP delta

#### Push Notifications
- `push_token` column added to User model (nullable)
- `POST /auth/push-token` — authenticated endpoint to register Expo push token
- `POST /internal/users/{id}/notify` — creates DB notification + sends Expo push in one call
- `user_svc/core/push.py` — Expo Push API integration (`https://exp.host/--/api/v2/push/send`)
- Push sent on: match found (both players), match resolved (winner/loser with RP delta), draw

#### Frontend — Animations & Haptics
- `WinnerBadge` component with pulsing Animated scale loop (1.0 → 1.12 → 1.0)
- Match-found banner: slides down from top with spring animation, holds 3s, slides back up
- Auto-polling battle feed every 10s when `queueStatus === "waiting"`, detects transition to "matched"
- Haptic feedback: Medium impact on star rating tap; Success/Error on submission; Success on post upload
- `expo-notifications` + `expo-haptics` installed
- `usePushNotifications` hook: requests permission, registers token with server, handles foreground alerts

#### Production Hardening
- Health checks now report upstream dependency status (using `/docs` to avoid circular chains)
- Background asyncio task in league-service expires stale `waiting` queue entries after 30 minutes (runs every 5 min)
- `tier_changed` field in award response for future rank-up animations
- `rank_points` added to internal batch user lookup response

### Changed
- `league_svc/core/points.py` — complete rewrite with ELO logic, notifications, structured logging
- `user_svc/routers/internal.py` — added `notify` and `push-token` endpoints, added `rank_points` to batch response
- `league_svc/routers/internal.py` — added `ranked/enter` endpoint; renamed from `attach_post_to_matchup`-only router
- `content_svc/routers/posts.py` — always calls `enter_ranked_queue()` for public posts after creation
- `services/*/main.py` health checks — now include upstream dependency status

### Fixed
- Battle auto-matching: two users posting to the same vibe now automatically get matched without any manual steps

---

## [Feature] — Wardrobe Tab & AI Outfit Engine

### Added
- `/ai/wardrobe/items` CRUD endpoints
- FashionSigLIP (768d) visual embeddings per wardrobe item
- `suggest` and `complete` outfit recommendation endpoints
- Wardrobe tab in mobile app with outfit suggestion UI
- Item display images on solid black/white background (no gaussian blur)
- `wardrobeApi.react()` — save/reject outfit suggestions

---

## [Feature] — Social Layer (Likes, Comments, Follows)

### Added
- `POST /posts/{id}/like` — toggle like
- `GET/POST/DELETE /posts/{id}/comments` — comment thread
- `POST /follows/{user_id}` — follow/unfollow
- `GET /users/{id}/followers` / `following`
- Following-only feed (`?following=true`)
- Notification model and router for all notification types

---

## [Feature] — Battle & League System

### Added
- League CRUD with public/private/rank types
- Matchup generation, post attachment, and resolution
- `POST /leagues/{id}/matchups/generate` and `/resolve`
- Battle feed (`GET /feed/battles`)
- XP awards: +50 XP win, +10 XP loss, +15 XP draw
- Season system with rank league auto-assignment

---

## [Foundation] — Microservice Bootstrap

### Added
- 5-service Docker Compose stack: gateway, user, content, league, ai
- JWT authentication across all services via shared secret
- Internal service-to-service API pattern (`/internal/*`)
- Nginx reverse proxy with security headers
- GitHub Actions CI pipeline (lint + integration tests)
- React Native Expo app with tab navigation
