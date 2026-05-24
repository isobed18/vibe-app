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

Start with `TASKS_AI.md`:

```text
TASK-AI-01 - Define Vibe Taxonomy
TASK-AI-02 - Dataset Discovery
TASK-AI-03 - Scraper DB and Dedup
```
