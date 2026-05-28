# AI Handoff

Read these in order:

1. `docs/AI_VIDEO_REVIEW_PIPELINE.md`
2. `docs/PRODUCT_SIMPLIFICATION_PLAN.md`
3. `AI_FEATURES.md`
4. `TASKS_AI.md`

## What Works Now

- Scraped style images exist locally under `data/raw`.
- FASHN Gaussian-noise full-image preprocessing exists and was used for the current FashionSigLIP classifier experiment.
- Video AI review is wired as a development pipeline:
  - sample 3 middle frames
  - preprocess frames with FASHN foreground + Gaussian noise
  - aggregate the visual classifier prediction
  - send the same 3 frames to the VLM for one overall score
- The mobile app can request video-based AI review after posting.
- The swipe deck now uses local scraped style images instead of placeholder random images.

## Helper Commands

Run local video review helper:

```bash
python scripts/run_video_vibe_review_server.py --host 0.0.0.0 --port 8010
```

Restart item-region dataset preparation:

```bash
python -m pipeline.segmentation.prepare_fashn_item_regions_dataset
```

Seed dev vibes/users:

```bash
python scripts/seed_vibes_http.py
```

Reset posts for manual app testing:

```bash
python scripts/reset_posts_http.py
```

## Current Stance

Do not spend more time training before the next product pass unless a specific metric question comes up. The fastest path is to use the local VLM for vibe scoring and explanation while product UX and ranked matchmaking are simplified.
