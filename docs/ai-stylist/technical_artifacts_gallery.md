# Technical Artifacts Gallery

This page documents the current AI-side artifacts and the experiments that led to them.

## 1. Clean Production Segmentation

Production segmentation writes compact training artifacts only:

- raw image stays in `data/raw/<vibe>/<image_id>.jpg`
- detections and metadata go to `_sam2_masks.json`
- masks go to compressed `_sam2_masks.npz`
- no preview JPG
- no crop JPG

The visual sheet below was generated only for QA:

![Segmentation smoke test](../../data/item_pipeline/segmentation_test/segmentation_test_contact_sheet.jpg)

Observation:

- The masks are useful for item-level training.
- Collage-style Pinterest images can still be segmented, but they should be filtered later for clean outfit training.
- Multiple shoe detections are acceptable; left/right shoes should remain separate spatial objects unless a downstream pairing layer merges them.

## 2. VLM Prompt Input Comparison

We tested three VLM item-annotation input modes:

| Mode | Images sent to VLM | Finding |
|---|---|---|
| `crop_sheet` | full image + numbered crop sheet | Good detail, but can trust bad crops too much |
| `boxed_full` | numbered full image only | Better spatial grounding, weaker item detail |
| `full_boxed_crop_sheet` | full image + numbered full image + numbered crop sheet | Best balance |

Readable HTML report:

```text
data/vlm_input_comparison/comparison_report.html
```

Contact sheet:

![VLM input comparison](../../data/vlm_input_comparison/comparison_contact_sheet.jpg)

Example-level sheets:

![Example 1](../../data/vlm_input_comparison/example_01_old_money_comparison.jpg)

![Example 2](../../data/vlm_input_comparison/example_02_old_money_comparison.jpg)

![Example 3](../../data/vlm_input_comparison/example_03_coquette_comparison.jpg)

![Example 4](../../data/vlm_input_comparison/example_04_coquette_comparison.jpg)

Current prompt rule:

Descriptions must be visual-only. The prompt forbids phrases such as `ideal for`, `suitable for`, `pairs well with`, and `completes the outfit`.

## 3. Current Style-Aware Training Path

The immediate baseline is:

1. scrape style/vibe folders from Pinterest
2. treat folder vibe as weak positive label
3. create stratified train/val/test JSONL splits
4. try a frozen fashion backbone with a small style compatibility head
5. move to segmented item-set training if full-image validation is weak

Backbone priority:

1. `Marqo/marqo-fashionSigLIP`
2. `Marqo/marqo-fashionCLIP`

Why:

- Both are fashion-domain image/text embedding models.
- They are better aligned to fashion product/item semantics than generic CLIP.
- They are not outfit compatibility models, so full-image training is only a baseline.

## 4. Current Production Data Roots

```text
data/raw
data/item_pipeline/segmentation_v1
data/splits/vibe_full_image_v1
```

`data/raw` and `data/item_pipeline` are local data roots and may be junctions to `D:\WardrobeAwareData`.

## 5. Daily CLI Entry Point

Use:

```powershell
python -m pipeline.ai_cli info
```

See:

```text
docs/ai-stylist/AI_CLI.md
```
