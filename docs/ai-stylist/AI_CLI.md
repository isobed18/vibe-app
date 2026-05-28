# AI CLI Helper

Use this helper for day-to-day AI pipeline work:

```powershell
python -m pipeline.ai_cli <command> [options]
```

The CLI wraps the useful scripts we are actively using and keeps exploration commands separate from production data export.

## Status

```powershell
python -m pipeline.ai_cli info
```

Shows:

- raw image counts by vibe
- total raw image count
- segmentation artifact count
- split manifest
- running scraper / segmentation / VLM / train processes

## Scraping

Scrape one vibe once:

```powershell
python -m pipeline.ai_cli scrape-style --vibe old_money --limit 100
```

Continuously scrape a vibe list:

```powershell
python -m pipeline.ai_cli scrape-continuous `
  --vibes old_money streetwear mens_old_money mens_streetwear `
  --per-vibe-limit 100 `
  --sleep-minutes 1 `
  --jitter-seconds 45 `
  --max-cycles 0
```

Notes:

- Scraping uses `gallery-dl` against Pinterest search URLs.
- It is local. No paid API is used.
- Downloaded images go under `data/raw/<vibe>`.
- The current `data/raw` folder is a junction to `D:\WardrobeAwareData\raw`.

## Visual Segmentation Probe

Use this when we want to look at masks visually:

```powershell
python -m pipeline.ai_cli segmentation-probe --vibe streetwear --output-dir data/mask_preview/cli_probe
```

Or with a specific image:

```powershell
python -m pipeline.ai_cli segmentation-probe `
  --image data\raw\streetwear\some_image.jpg `
  --output-dir data\mask_preview\cli_probe
```

This writes preview images. It is for QA only, not training.

## Production Segmentation Batch

Use this for training-ready segmentation artifacts:

```powershell
python -m pipeline.ai_cli segmentation-batch --workers 3 --background
```

Default output:

```text
data/item_pipeline/segmentation_v1/<vibe>/<image_id>/
```

Artifact format:

- `<image_id>_sam2_masks.json`: image path, detector labels, scores, boxes, mask path
- `<image_id>_sam2_masks.npz`: compressed mask tensor
- no raw image copy
- no preview image
- no crop image

This keeps the training data clean. Raw images stay in `data/raw`; segmentation only stores spatial annotations and masks.

Foreground small test:

```powershell
python -m pipeline.ai_cli segmentation-batch `
  --vibes old_money streetwear `
  --limit 8 `
  --workers 1 `
  --output-dir data/item_pipeline/segmentation_smoke_clean
```

Background full run:

```powershell
python -m pipeline.ai_cli segmentation-batch `
  --workers 3 `
  --background `
  --output-dir data/item_pipeline/segmentation_v1
```

Logs:

```text
logs/segmentation/segmentation_shard_0_of_3.out.log
logs/segmentation/segmentation_shard_1_of_3.out.log
logs/segmentation/segmentation_shard_2_of_3.out.log
```

## VLM Vibe Score Probe

Use this for one image and one requested vibe:

```powershell
python -m pipeline.ai_cli vlm-score `
  --image data\raw\streetwear\some_image.jpg `
  --vibe "sunny streetwear 🌞"
```

This is exploratory. It does not write training data.

## VLM Item Prompt Comparison

Run the prompt input-mode comparison:

```powershell
python -m pipeline.ai_cli vlm-compare --limit 4
python -m pipeline.ai_cli vlm-report
```

Open:

```text
data/vlm_input_comparison/comparison_report.html
```

The modes are:

- `crop_sheet`: full image + crop sheet
- `boxed_full`: numbered full image only
- `full_boxed_crop_sheet`: full image + numbered full image + crop sheet

Current decision: `full_boxed_crop_sheet` is the best VLM annotation input mode when VLM item descriptions are needed.

## Train / Val / Test Split

Create split manifests:

```powershell
python -m pipeline.ai_cli split
```

Default output:

```text
data/splits/vibe_full_image_v1/
```

The split writer does not copy images. It only writes JSONL manifests with raw image paths and vibe labels.

## Useful Underlying Scripts

These are the scripts wrapped by the CLI:

| Task | Script |
|---|---|
| One-shot Pinterest scrape | `pipeline.scraper.pinterest_gallerydl_scraper` |
| Continuous scrape | `pipeline.scraper.continuous_scrape` |
| Visual segmentation probe | `pipeline.segmentation.sam2_mask_preview` |
| Production segmentation batch | `pipeline.segmentation.batch_sam2_masks` |
| VLM single-vibe scoring | `pipeline.vlm.score_single_vibe` |
| VLM prompt comparison | `pipeline.vlm.compare_segmentation_vlm_inputs` |
| VLM HTML report | `pipeline.vlm.render_vlm_input_comparison_report` |
| Dataset split manifests | `pipeline.train.create_vibe_splits` |

## What Not To Use For Production

These are probe/legacy areas and should not be treated as training source of truth:

- `data/mask_preview`
- `data/vlm_input_comparison`
- `data/item_pipeline/segmentation_test`
- `data/item_pipeline/segmentation_smoke_clean`
- old `e2e_*` and brand scrape folders

Production training inputs should come from:

- raw images: `data/raw`
- segmentation artifacts: `data/item_pipeline/segmentation_v1`
- split manifests: `data/splits/vibe_full_image_v1`
