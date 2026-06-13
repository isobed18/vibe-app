# Screenshot Guide for Final Report V2

This guide matches `docs/final_report_enhanced_v2.docx`.

The report now has screenshot placeholders for **Figure 6.1 through Figure 6.14**.
Use this file as the capture checklist. Save all screenshots under
`docs/screenshots/` and short clips under `docs/videos/`.

## 0. Before Capturing

Backend should be running before you start Expo.

```powershell
cd C:\Users\ishak\WardrobeAware
docker compose ps
```

Expected services:

- `gateway` on `http://localhost:8000`
- `user-service` on `http://localhost:8001`
- `content-service` on `http://localhost:8002`
- `league-service` on `http://localhost:8003`
- `ai-service` on `http://localhost:8004`
- `redis`
- `minio`

Quick health check:

```powershell
Invoke-WebRequest -UseBasicParsing http://localhost:8000/health
Invoke-WebRequest -UseBasicParsing http://localhost:8001/health
Invoke-WebRequest -UseBasicParsing http://localhost:8002/health
Invoke-WebRequest -UseBasicParsing http://localhost:8003/health
Invoke-WebRequest -UseBasicParsing http://localhost:8004/health
```

Then start only the mobile client:

```powershell
cd C:\Users\ishak\WardrobeAware\vibe-app
npx expo start
```

## 1. Optional Demo Data

For a clean presentation state, use the demo seeder. It creates demo users, one
active weekly vibe, follows, ranks, streaks, and wardrobe items. It intentionally
does not create feed posts, so you can capture the upload and ranked flow live.

Use this when you want a fresh demo:

```powershell
cd C:\Users\ishak\WardrobeAware
python scripts/seed_presentation_demo.py --reset-db --per-slot 4
```

Use this if you do not want to delete users, but still want seeded demo content:

```powershell
python scripts/seed_presentation_demo.py --per-slot 4
```

All demo users use:

```text
password: vibe1234
```

Good accounts for screenshots:

- `aylin.demo@example.com`
- `mert.demo@example.com`
- `kaan.demo@example.com`
- `selin.demo@example.com`

## 2. Capture Rules

- Mobile screenshots should be portrait, full screen, no desktop crop.
- Capture at least one screenshot per report placeholder.
- If an animation is brief, screen record first and extract a frame.
- File names below are the expected names. Keep them stable so they can be
  inserted into the report quickly.
- Do not show private tokens, terminal secrets, or personal accounts.
- Ratings must be shown as anonymous aggregate/user-owned state only. Do not
  imply the post owner can see who rated.

Frame extraction example:

```powershell
ffmpeg -i docs/videos/ranked_match_found.mp4 -ss 00:00:01.2 -vframes 1 docs/screenshots/report_6_8_vs_intro.png
```

## 3. Final Report V2 Screenshots

### Figure 6.1 - Feed and Post Interaction

File:

```text
docs/screenshots/report_6_1_feed.png
```

Capture:

1. Open the Feed tab.
2. Show one normal video post.
3. Make sure these are visible:
   - author name/avatar
   - follow button
   - caption
   - star rating row
   - like/comment counts
4. Prefer a post that has at least one rating or like so the UI is not empty.

### Figure 6.2 - Battle Workflow Screen

File:

```text
docs/screenshots/report_6_2_battle.png
```

Capture:

1. Open the Battles tab or a VS post in the feed.
2. Show an active VS battle.
3. Keep both outfit videos visible if possible.
4. Make sure these are visible:
   - both usernames
   - both rank badges/rings
   - central VS badge
   - per-side star rating controls
5. Do not capture your own battle if the UI lets you vote; the correct product
   behavior is spectator voting.

### Figure 6.3 - Wardrobe Item Management

File:

```text
docs/screenshots/report_6_3_wardrobe.png
```

Capture:

1. Open Wardrobe.
2. Show the wardrobe grid.
3. Include several clothing items.
4. Make category labels/status chips visible.
5. If possible, include one item with processing/pending state and others done.

### Figure 6.4 - AI Outfit Recommendation Screen

File:

```text
docs/screenshots/report_6_4_recommend.png
```

Capture:

1. Open Wardrobe.
2. Select or open the recommendation flow.
3. Prefer the Polyvore/catalog recommendation mode or a modal that shows
   recommendation scores.
4. Make sure compatibility percentages or score chips are visible.
5. If category shelves are available, include at least two categories in frame.

### Figure 6.5 - Wardrobe AI Metadata and Recommendation Evidence

File:

```text
docs/screenshots/report_6_5_wardrobe_ai.png
```

Capture:

1. Open one wardrobe item detail view.
2. Show AI metadata:
   - generated item name
   - detected category
   - dominant colors
   - style tags or descriptive tags
   - AI status
3. Keep the original item image visible if the layout allows it.

### Figure 6.6 - Instant-Feedback Montage

File:

```text
docs/screenshots/report_6_6_feedback_montage.png
```

Capture as a 2x2 montage. Use screen recordings and extract frames if needed.

Include four moments:

1. Star-burst rating overlay.
2. XP or level-up celebration.
3. Badge unlock or post shared celebration.
4. Battle win/defeat or streak celebration.

Source files may also be saved individually:

```text
docs/screenshots/feedback_stars.png
docs/screenshots/feedback_xp.png
docs/screenshots/feedback_badge.png
docs/screenshots/feedback_battle.png
```

### Figure 6.7 - Ranked Profile or Battle Rank Panel

File:

```text
docs/screenshots/report_6_7_rank_panel.png
```

Capture:

1. Open Profile or Battles.
2. Show rank tier, RP, battle stats, and streak values.
3. Prefer a demo user with a visible higher tier so the rank system looks real.
4. If promotion/demotion shield state is visible, include it.

### Figure 6.8 - VS Match-Found Intro

File:

```text
docs/screenshots/report_6_8_vs_intro.png
```

Capture:

1. Use two demo accounts with close RP.
2. Submit a ranked post for the weekly vibe from account A.
3. Submit a ranked post for the same weekly vibe from account B.
4. Screen record account B when the match is found.
5. Extract a frame where:
   - VS animation is visible
   - both profile photos are visible
   - rank rings/badges are visible

### Figure 6.9 - Recommendation Modes and Per-Category Shelves

File:

```text
docs/screenshots/report_6_9_recommend_modes.png
```

Capture:

1. Open the recommendation UI from Wardrobe.
2. Show the available recommendation modes:
   - build from closet
   - complete from closet
   - Polyvore/catalog suggestions
3. If possible, show per-category shelves such as tops, bottoms, shoes, bags, or
   accessories.

### Figure 6.10 - Wardrobe Item AI Metadata

File:

```text
docs/screenshots/report_6_10_item_metadata.png
```

Capture:

1. Open a completed wardrobe item.
2. Focus tightly on item metadata.
3. Include category, colors, tags, and generated label/description.
4. This can be similar to Figure 6.5, but make this one closer and more metadata
   focused.

### Figure 6.11 - Swipe Style Discovery

File:

```text
docs/screenshots/report_6_11_swipe.png
```

Capture:

1. Open Swipe.
2. Show one style/card item.
3. Make pass, like, and save controls visible.
4. If possible, capture the card mid-drag or after a saved action.
5. Include daily/batch progress if it is visible.

### Figure 6.12 - Metrics or Grafana Evidence

File:

```text
docs/screenshots/report_6_12_metrics.png
```

Capture one of these:

Option A - Prometheus metrics:

```powershell
Invoke-WebRequest -UseBasicParsing http://localhost:8001/metrics
Invoke-WebRequest -UseBasicParsing http://localhost:8004/metrics
```

Show request counters or latency histogram lines.

Option B - Grafana:

1. Open `http://localhost:3000` if Grafana is running.
2. Show a service latency/request panel.
3. Include the panel title and service labels.

### Figure 6.13 - Gateway/Topology Operational Annotation

File:

```text
docs/screenshots/report_6_13_topology_ops.png
```

Capture:

1. Use the existing architecture/topology diagram from the report or README.
2. Annotate or crop it so these are visible:
   - gateway rate limits
   - internal route blocking
   - Redis cache
   - metrics endpoints
   - AI service / host ML helper boundary
3. If you do not annotate manually, export the existing topology figure and use
   it as the base screenshot.

### Figure 6.14 - Notification Feed

File:

```text
docs/screenshots/report_6_14_notifications.png
```

Capture:

1. Open Notifications.
2. Show notification rows for at least two event types, ideally:
   - like
   - comment
   - match found
   - battle result
   - rank/streak/badge
3. Do not show rating-rater identity because ratings are anonymous.

## 4. Recommended Capture Order

Use this order to avoid fighting the app state:

1. Run Docker health checks.
2. Optionally seed demo data.
3. Start Expo.
4. Login as the first demo user.
5. Capture Figure 6.3, 6.4, 6.5, 6.9, 6.10 from Wardrobe.
6. Capture Figure 6.11 from Swipe.
7. Create one normal post and capture Figure 6.1.
8. Use a second account/device to create a ranked match.
9. Capture Figure 6.8 during match-found animation.
10. Capture Figure 6.2 from the active VS battle.
11. Capture Figure 6.7 from Profile/Battles rank panel.
12. Capture Figure 6.14 from Notifications.
13. Capture Figure 6.12 metrics and Figure 6.13 topology from desktop.
14. Build Figure 6.6 montage from the strongest feedback frames.

## 5. Video Clips to Record

These are useful for README and presentation backup.

| File | Flow |
|---|---|
| `docs/videos/demo_full.mp4` | Login -> feed -> rate a post -> wardrobe -> recommendation -> post outfit |
| `docs/videos/instant_feedback.mp4` | post shared -> XP -> badge -> like burst -> star burst |
| `docs/videos/ranked_match_found.mp4` | two accounts submit ranked weekly-vibe posts -> match-found VS intro |
| `docs/videos/wardrobe_ai.mp4` | upload wardrobe item -> pending AI state -> completed metadata -> recommendation |
| `docs/videos/swipe.mp4` | swipe right, swipe left, save/down action, open saved items |

## 6. Where Screenshots Go in the Report

The placeholders are already in `docs/final_report_enhanced_v2.docx`.

Insert each PNG into the matching placeholder:

- `report_6_1_feed.png` -> Figure 6.1
- `report_6_2_battle.png` -> Figure 6.2
- `report_6_3_wardrobe.png` -> Figure 6.3
- `report_6_4_recommend.png` -> Figure 6.4
- `report_6_5_wardrobe_ai.png` -> Figure 6.5
- `report_6_6_feedback_montage.png` -> Figure 6.6
- `report_6_7_rank_panel.png` -> Figure 6.7
- `report_6_8_vs_intro.png` -> Figure 6.8
- `report_6_9_recommend_modes.png` -> Figure 6.9
- `report_6_10_item_metadata.png` -> Figure 6.10
- `report_6_11_swipe.png` -> Figure 6.11
- `report_6_12_metrics.png` -> Figure 6.12
- `report_6_13_topology_ops.png` -> Figure 6.13
- `report_6_14_notifications.png` -> Figure 6.14

