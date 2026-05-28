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
- Item-region style-fit training is available:
  - `pipeline/train/extract_item_region_embeddings.py`
  - `pipeline/train/train_item_set_style_fit.py`
  - summary: `docs/ai-stylist/item_set_style_fit_training.md`

## Helper Commands

Run local video review helper:

```bash
python scripts/run_video_vibe_review_server.py --host 0.0.0.0 --port 8010
```

Restart item-region dataset preparation:

```bash
python -m pipeline.segmentation.prepare_fashn_item_regions_dataset
```

Extract item-region embeddings:

```bash
python -m pipeline.train.extract_item_region_embeddings \
  --splits-dir data/splits/fashn_item_regions_v1 \
  --output-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --groups-yaml pipeline/taxonomy/vibe_groups_v2.yaml
```

Train item-set style fit without item intrusion negatives:

```bash
python -m pipeline.train.train_item_set_style_fit \
  --embedding-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --output-dir models/item_set_style_fit_cross_negative_v1
```

Train item-set style fit with item intrusion negatives:

```bash
python -m pipeline.train.train_item_set_style_fit \
  --embedding-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --output-dir models/item_set_style_fit_intrusion_negative_v1 \
  --intrusion-negatives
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
