# VIBE-AI - Revive State

> Read this first when resuming AI recommendation work.

## Role

You are working on the AI recommendation/style-understanding side.

The current mission is to build a **vibe-aware model**, not a generic outfit compatibility model.

## Product Goal

Given an image or outfit and a requested app vibe, predict:

```text
compatible | non-compatible | uncertain
```

The model should learn visual and semantic style fit:
- visual cues from outfits/items,
- vibe labels and descriptions,
- human-reviewed examples,
- hard negatives that are visually close but stylistically wrong,
- later, user taste feedback.

## Important Context

Prior work in this repo tried FashionCLIP + Polyvore fine-tuning. It was not fully satisfying for the current goal because Polyvore teaches generic outfit compatibility more than vibe-conditioned style understanding.

Keep prior code and experiments as baselines. Do not optimize the new roadmap around Polyvore alone.

## Current Direction

1. Define `pipeline/taxonomy/vibes.yaml`.
2. Research/download useful existing datasets only if license and image availability are clear.
3. Scrape candidate images from Pinterest-style sources, Google Images providers, fashion/editorial sites, and brand/lookbook pages.
4. Deduplicate and quality-filter candidates.
5. Send candidates to Telegram for human approval/relabel/reject/ambiguous.
6. Optionally use a local VLM to prelabel and describe images, but humans remain source of truth.
7. Export a reviewed vibe dataset.
8. Train a minimum image-to-vibe classifier without VLM first.
9. Convert it into vibe compatibility scoring, then train a stronger vibe-conditioned/contrastive model with hard negatives.
10. Integrate behind `ai-service` with fallback to current tag-based recommender.

Important: no-key generic search providers are probe-only. If they return unrelated images, that is expected; do not export those records into a training dataset.

## Next Move

Start with `docs/ai-stylist/AI_OVERVIEW.md`, then `TASKS_AI.md`:

```text
TASK-AI-04/05 - Replace noisy probe scraping with structured provider-based scraping
TASK-AI-07/08 - Add Telegram review and optional VLM descriptions
TASK-AI-09 - Export only approved reviewed examples
```

Useful new references:

- `docs/ai-stylist/AI_OVERVIEW.md`
- `docs/ai-stylist/scrape_status_report.md`
- `docs/ai-stylist/style_pipeline_gallery.ipynb`
- `docs/ai-stylist/scraping_vlm_strategy.md`
- `pipeline/scraper/source_strategy.yaml`
- `pipeline/vlm/model_registry.yaml`
- `pipeline/vlm/prompts/vibe_description.txt`
- `docs/ai-stylist/research_report.md`
- `docs/ai-stylist/system_report.md`
- `pipeline/train/backbone_registry.yaml`
- `docs/ai-stylist/training_strategy.md`
- `pipeline/train/training_strategy.yaml`
- `docs/ai-stylist/problem_definition_tr.md`
- `docs/ai-stylist/outfit_compatibility_repo_review.md`

Current practical status:

- Pinterest `gallery-dl` scraping works locally and has produced 24k+ pending candidates across 50+ styles.
- One-shot scraper processes stop normally after their limit/query batch is exhausted.
- Continuous scrape can stay alive in the background and should be used for long-running collection.
- SAM2 mask preview is working well through `pipeline.segmentation.sam2_mask_preview`; do not change its model path unless there is a clear regression or replacement test.
- FASHN human parser works as a fashion-domain semantic mask/taxonomy helper.
