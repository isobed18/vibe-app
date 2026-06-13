# Screenshot & Video Placement Guide

This guide tells you **exactly what to capture** for every image/video slot in
the **final report** and the **README**, and where each file goes.

- Mobile screenshots: capture on a phone (or Expo Go) at full screen, portrait.
- Diagrams: export at ≥ 1600 px wide, PNG.
- Videos: 10–25 s, MP4, portrait for phone flows. Trim dead time.
- Save app screenshots to `docs/screenshots/` and clips to `docs/videos/`.

Run the demo seeder first so the feed is clean and matchmaking works:
`python scripts/seed_presentation_demo.py` (2 female + 2 male users at similar
RP so battles actually match).

---

## A. Final report (`docs/final/CENG442_Sub2_Implementation_Report.docx`)

The report already embeds architecture diagrams (Figures 1.1–7.1). The slots that
are **still empty and need real app screenshots** are in Section 6. Capture these:

| Report slot | Capture | Suggested file | Caption already in report |
|---|---|---|---|
| **Figure 6.1** | Feed screen: a video post with star-rating row, like/comment counts, follow button visible | `report_6_1_feed.png` | "Feed and post interaction screen." |
| **Figure 6.2** | Battle screen: an active VS with two stacked videos, both usernames + rank, the VS badge | `report_6_2_battle.png` | "Battle workflow screen." |
| **Figure 6.3** | Wardrobe grid: several items with category labels + an AI-status badge (one "processing", others done) | `report_6_3_wardrobe.png` | "Wardrobe item management screen." |
| **Figure 6.4** | Recommendation modal: the **Polyvore catalog** mode showing per-category shelves (tops/bottoms/shoes…) with compatibility % | `report_6_4_recommend.png` | "AI outfit recommendation screen." |
| **Figure 6.5** | Wardrobe item detail: AI metadata (name, category, dominant colors, style tags) on one item | `report_6_5_wardrobe_ai.png` | "Wardrobe AI metadata and recommendation evidence." |

### Strongly recommended additions to the report (instant-feedback was a major effort)

The report only mentions feedback animations briefly (§7.2/§7.4). Add a short
subsection in **Section 5 (Challenges) or Section 6 (Demo)** titled
*"Instant-Feedback UX"* with 1–2 of these captures so the grading reflects the work:

| New slot | Capture | Suggested file |
|---|---|---|
| Instant feedback A | Star-burst overlay: rate a post 4–5★ and screenshot the big stars + light effect | `report_feedback_stars.png` |
| Instant feedback B | Post-share celebration or badge-unlock overlay (confetti + check / badge) | `report_feedback_badge.png` |
| Instant feedback C (optional) | Ranked **match-found VS intro** mid-animation (rank rings + versus) | `report_feedback_vs.png` |

> Tip: also reference the verbatim diagram screenshots in the report when you talk
> about architecture in your 10-slide presentation PDF — reuse `architecture.png`.

---

## B. README (`README.md`) gallery

| README placeholder file | Capture |
|---|---|
| `docs/screenshots/feed.png` | Feed with a post + rating/like/comment row |
| `docs/screenshots/battle_vs.png` | Active VS battle (two videos + ranks + VS badge) |
| `docs/screenshots/wardrobe.png` | Wardrobe grid with AI-status badges |
| `docs/screenshots/recommend_polyvore.png` | Polyvore recommendation modal, per-category shelves |
| `docs/screenshots/recommend_modes.png` | The 3 mode chips (Dolaptan kombin / tamamla / Polyvore) visible |
| `docs/screenshots/feedback_stars.png` | Star-burst rating overlay |
| `docs/screenshots/feedback_xp.png` | "+N XP" celebration overlay (XP star) |
| `docs/screenshots/feedback_badge.png` | Badge-unlock overlay (badge + confetti) |
| `docs/screenshots/feedback_win.png` | Battle **win** (trophy + fireworks) — or `feedback_defeat.png` for the loss |
| `docs/screenshots/architecture.png` | The architecture diagram (export the report's topology figure) |

---

## C. Videos (README + presentation)

| File | Flow to record |
|---|---|
| `docs/videos/demo_full.mp4` | Login → feed → rate a post → open wardrobe → recommend → post an outfit |
| `docs/videos/instant_feedback.mp4` | Montage: post-share confetti → +XP → badge, then a like burst, a 5★ star burst, a battle win, a streak flame |
| `docs/videos/ranked_match_found.mp4` | Two phones (or two accounts): post ranked on both → the second triggers **match found** → VS intro animation plays |
| `docs/videos/wardrobe_ai.mp4` | Upload a clothing photo → segmentation preview → AI annotation appears (pending → done) → ask for a recommendation |
| `docs/videos/swipe.mp4` | Style swipe: swipe right (like), left (pass), **down (save)**, then open Saved |

---

## D. How to capture the instant-feedback overlays (they're brief)

The celebration overlays auto-dismiss. To capture them reliably:
- **Star burst:** on the feed or a battle, tap a star — the N-star cascade stays ~2.3 s. Screenshot immediately, or screen-record and grab a frame.
- **Post / XP / badge:** these queue back-to-back after posting; screen-record the post submit and extract frames.
- **Win / Defeat:** resolve a matchup (use the demo seeder + `scripts` to resolve, or have the opponent's side rated) — the celebration fires from the live WebSocket event.
- **VS intro:** fires on `match_found`; easiest with two accounts posting ranked to the same weekly vibe at similar RP.

Screen recording then extracting a frame (`ffmpeg -i clip.mp4 -ss 00:00:01.2 -vframes 1 out.png`) is the most reliable way to get the mid-animation stills.
