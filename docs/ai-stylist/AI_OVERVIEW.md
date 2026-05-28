# AI Overview

> Updated: 2026-05-26

This folder is the entry point for the Vibe style-aware AI work.

## What We Are Building

The AI goal is not generic fashion compatibility. The goal is:

```text
image or outfit + requested vibe -> compatible | non-compatible | uncertain
```

The important product split is:

- **Vibe Check**: score whether a full outfit fits the weekly/requested style.
- **Wardrobe**: recommend and score item combinations from cleaner user wardrobe items.

For now, because time is short, a local VLM can be used directly for scoring and explanation inside this project. That is acceptable as a product bridge. The larger long-term opportunity is to distill this style reasoning into a faster style-aware model trained on scraped, reviewed, and segmented outfit data.

## Read In This Order

1. `problem_definition_tr.md`
   - Turkish problem definition.
   - Explains style compatibility vs outfit compatibility, and full-image vs item-set questions.

2. `system_report.md`
   - Current implemented pipeline.
   - Scraping, VLM, segmentation, training head, and local test commands.

3. `AI_CLI.md`
   - Daily command entry point.
   - Wraps scraping, segmentation probes, production segmentation batch, VLM checks, reports, and splits.

4. `technical_artifacts_gallery.md`
   - Visual and technical summary of the experiments.
   - Points to segmentation and VLM comparison outputs.

5. `current_training_plan.md`
   - Immediate training plan for the 40k-ish scraped images.
   - Explains full-image baseline vs segmented item-set path.

6. `research_report.md`
   - Dataset, model, VLM, and segmentation research.
   - Includes FashionCLIP/FashionSigLIP and mask/domain-gap notes.

7. `scrape_status_report.md`
   - Current scrape volume, how scraping runs, why one-shot jobs stop, and how to continue.

8. `scrape_diagnosis_2026-05-26.md`
   - Latest segmentation throughput, scrape slowdown diagnosis, low-count style notes, and focused worker settings.

9. `training_strategy.md`
   - Training ideas: hard negatives, triplet/supervised contrastive loss, item-set style fit, and compatibility heads.

10. `outfit_compatibility_repo_review.md`
   - Notes from NGNN, OutfitTransformer, DiFashion, mmfashion, MCN, and VICTOR-style repos.

11. `style_pipeline_gallery.ipynb`
   - Local notebook for visual inspection.
   - Shows mask examples and one random raw image per scraped style.

## Daily CLI

Use the unified helper first:

```powershell
python -m pipeline.ai_cli info
```

See `AI_CLI.md` for commands.

## Implemented Scripts

### Scraping

- `pipeline.scraper.pinterest_gallerydl_scraper`
  - Local Pinterest search via `gallery-dl`.
  - No paid API.
  - Saves candidates under `data/raw/{vibe}/`.
  - Writes rows to `data/scraper.db`.

- `pipeline.scraper.continuous_scrape`
  - Repeats Pinterest scraping across a style list.
  - Useful for overnight/background collection.

- `pipeline.scraper.review_cli`
  - Local approve/reject/relabel pilot path before Telegram is wired.

### VLM

- `pipeline.vlm.prelabel`
  - Local Ollama VLM descriptions and item/taxonomy suggestions.

- `pipeline.vlm.score_single_vibe`
  - One image + one requested vibe.
  - Returns score, reason, and suggestion.

- `pipeline.vlm.segmentation_item_preview`
  - Runs or reuses segmentation, then asks the VLM to fill each detected box with a visible item label and short fashion description.
  - Saves a preview image with bbox + VLM item text, plus JSON for dataset inspection.
  - Useful for checking segmentation quality, scrape label noise, and gender/style presentation metadata.

- `pipeline.vlm.segment_describe_batch`
  - Batch version of the segmentation + VLM item pipeline.
  - Saves raw segmentation artifacts separately from VLM annotations and merged training JSON.
  - Preview overlays are disabled by default and only saved with `--save-preview`.

### Segmentation

- `pipeline.segmentation.zero_shot_item_boxes`
  - OWLv2 open-vocabulary item boxes and crops.

- `pipeline.segmentation.preview_item_boxes`
  - Quick visual box/crop QA.

- `pipeline.segmentation.sam2_mask_preview`
  - Current best mask path.
  - OWLv2 boxes -> Ultralytics SAM2.1 masks.
  - Do not change the model path lightly; current output is good.

- `pipeline.segmentation.batch_sam2_masks`
  - Production segmentation exporter.
  - Loads OWLv2 and SAM2 once per worker.
  - Writes clean JSON + compressed mask artifacts without preview/crop images by default.

- `pipeline.segmentation.fashion_parser_preview`
  - Fashion-domain semantic masks via `fashn-ai/fashn-human-parser`.
  - Better for taxonomy cleanup than generic SAM.

### Training

- `pipeline.export_dataset`
  - Exports reviewed rows to dataset splits.

- `pipeline.train.create_vibe_splits`
  - Creates stratified train/val/test JSONL manifests from raw vibe folders.
  - Does not copy raw images.

- `pipeline.train.extract_embedding_pairs`
  - Extracts Marqo FashionCLIP/FashionSigLIP-style pairs.

- `pipeline.train.train_vibe_head`
  - Trains a vibe-conditioned head over frozen embeddings.

- `pipeline.train.export_item_style_pairs`
  - Builds item-set style examples from segmented/VLM-extracted items.

- `pipeline.train.score_item_compatibility_proxy`
  - Temporary proxy only, not a real compatibility model.

## Current Recommendation

Use the current system in this order:

1. Keep scraping Pinterest by style keyword.
2. Use mask previews to verify segmentation quality on sampled styles.
3. Use VLM only where it saves time: descriptions, junk checks, and short-term vibe scoring.
4. Human-review only enough data to train the first baseline.
5. Train FashionCLIP/FashionSigLIP + a style head.
6. Add hard negatives from visually close styles.
7. Separate Vibe Check scoring from Wardrobe item compatibility in evaluation.
