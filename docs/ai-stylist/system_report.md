# Vibe AI - System Report

> Updated: 2026-05-26

## Target

Train a model that answers:

```text
image or outfit + requested vibe -> compatible | non-compatible | uncertain
```

The system is style-aware, not generic outfit compatibility.

## Architecture

```text
vibe taxonomy
  -> source strategy
  -> candidate scraping
  -> dedup and deterministic filtering
  -> VLM description/prelabel
  -> item extraction, gender presentation, taxonomy
  -> human review
  -> approved dataset export
  -> frozen fashion backbone embeddings
  -> trainable vibe compatibility head
  -> hard negative mining
  -> evaluation
  -> ai-service integration
```

## Implemented Now

| Component | Path | Status |
|---|---|---|
| Vibe taxonomy | `pipeline/taxonomy/vibes.yaml` | Exists and validates. |
| Source policy | `pipeline/scraper/source_strategy.yaml` | Added. |
| Source loader | `pipeline/scraper/strategy.py` | Added and tested. |
| Candidate DB | `pipeline/scraper/db.py` | Extended with review/VLM update helpers plus `gender_presentation`, `taxonomy_json`, `items_json`. |
| Scraper | `pipeline/scraper/style_image_scraper.py` | Strategy query mode, title reject terms, min-size policy, bad URL resilience. |
| Pinterest search scraper | `pipeline/scraper/pinterest_gallerydl_scraper.py` | Added local `gallery-dl` based keyword search path. |
| Review HTML | `pipeline/scraper/export_review_html.py` | Existing, tested. |
| Manual review CLI | `pipeline/scraper/review_cli.py` | Added for local approve/reject/ambiguous pilot batches. |
| VLM prompt | `pipeline/vlm/prompts/vibe_description.txt` | Added. |
| VLM model registry | `pipeline/vlm/model_registry.yaml` | Added. |
| VLM prelabel runner | `pipeline/vlm/prelabel.py` | Added. |
| Dataset export | `pipeline/export_dataset.py` | Added. |
| Embedding pair extraction | `pipeline/train/extract_embedding_pairs.py` | Added for Marqo FashionCLIP/OpenCLIP backbones. |
| Training strategy | `pipeline/train/training_strategy.yaml` | Added multi-task plan for style fit, item style fit, and item-together compatibility. |
| Trainable vibe head | `pipeline/train/vibe_head.py` | Added. |
| Head trainer | `pipeline/train/train_vibe_head.py` | Added for precomputed embedding pairs. |
| OWLv2 item boxes | `pipeline/segmentation/zero_shot_item_boxes.py` | Added for open-vocabulary item crops. |
| OWLv2 preview | `pipeline/segmentation/preview_item_boxes.py` | Added for visual QA. |
| OWLv2 + SAM2 masks | `pipeline/segmentation/sam2_mask_preview.py` | Added and tested locally on Windows/CUDA. |
| Fashion parser masks | `pipeline/segmentation/fashion_parser_preview.py` | Added and tested with `fashn-ai/fashn-human-parser`. |
| Segment + VLM batch | `pipeline/vlm/segment_describe_batch.py` | Added. Writes immutable segmentation artifacts, separate VLM item JSON, and a merged JSON layer. Preview images are opt-in with `--save-preview`. |

## Model Plan

### V0

Use `Marqo/marqo-fashionCLIP` as frozen image/text encoder.

Train:

```text
image_embedding + vibe_text_embedding -> compatible / non-compatible / uncertain
```

Head features:

```text
[image, vibe_text, abs(image - vibe_text), image * vibe_text]
```

Training command shape:

```text
python -m pipeline.train.extract_embedding_pairs --dataset-dir dataset/vibe_v1 --split train
python -m pipeline.train.train_vibe_head --train-jsonl dataset/vibe_v1/train_pairs.jsonl
```

### V1

Add hard negatives:

- random cross-vibe negatives,
- nearest-neighbor cross-vibe negatives,
- explicit human-reviewed "not this vibe" examples.

### V2

Compare:

- Marqo FashionSigLIP,
- SigLIP 2,
- OpenCLIP DFN,
- optional contrastive fine-tuning.

## Scraping Test Result

Test:

```text
python -m pipeline.scraper.style_image_scraper --vibe old_money --limit 8 --provider bing --db data/test_scraper.db --data-dir data/test_raw --query-mode strategy
```

Result:

```json
{
  "seen": 9,
  "downloaded": 6,
  "inserted": 6,
  "duplicates": 0,
  "filtered": 0,
  "failed": 3
}
```

Manual visual review: failed quality. The sample contained mostly non-fashion images. Conclusion: Bing/DuckDuckGo remain probe-only and should not feed training.

Pinterest `gallery-dl` test:

```text
python -m pipeline.scraper.pinterest_gallerydl_scraper --vibe old_money --limit 8 --db data/e2e_scraper.db --data-dir data/e2e_raw
python -m pipeline.scraper.pinterest_gallerydl_scraper --vibe preppy --limit 8 --db data/e2e_scraper.db --data-dir data/e2e_raw
```

Result:

```text
old_money: 8 inserted / 0 failed
preppy: 8 inserted / 0 failed
```

Manual visual review: good enough for a local pilot. The old-money batch contained relevant full-body outfits and outfit collages. The preppy batch contained relevant preppy/old-money-adjacent outfits; at least one image looked AI-generated, so source/type flags still matter.

VLM test:

```text
python -m pipeline.vlm.prelabel --db data/e2e_scraper.db --limit 1 --model qwen2.5vl:3b --dry-run
python -m pipeline.vlm.prelabel --db data/e2e_scraper.db --limit 1 --model qwen2.5vl:7b --dry-run
```

Both models produced valid structured JSON after the runner retry/longer-output fix. The VLM correctly described garments and suggested nearby vibes such as `preppy`, `old_money`, and `quiet_luxury`.

Next VLM schema version adds:

- `gender_presentation`
- per-item extraction
- taxonomy buckets for tops, bottoms, outerwear, shoes, bags, accessories, one-piece, unknown

For v1 this is VLM item extraction. For v2, add a real segmentation model so item boxes/masks are grounded visually before taxonomy export.

Segmentation/mask test:

```text
python -m pipeline.segmentation.sam2_mask_preview --root data/raw --vibe y2k --output-dir data/mask_preview/y2k
python -m pipeline.segmentation.fashion_parser_preview --root data/raw --vibe y2k --output-dir data/fashion_parser_preview/y2k
```

Result: both paths work on the local Windows + RTX 3090 setup. SAM2.1 tiny downloaded and produced prompted masks from OWLv2 boxes. FASHN human parser produced semantic fashion masks (`top`, `skirt`, `glasses`) on the same Y2K image. SAM2 is better for clean boundaries; fashion parsing is better for taxonomy labels.

Segment + VLM item description pipeline:

```text
python -m pipeline.vlm.segment_describe_batch --vibes old_money preppy mens_streetwear --limit-per-vibe 5 --output-dir data/item_pipeline --model qwen2.5vl:7b --skip-existing
```

Artifacts are separated on purpose:

```text
segmentation/<image>_sam2_masks.json      # raw OWLv2 + SAM2 result
segmentation/<image>_sam2_masks.npy       # raw masks
segmentation/segmentation_normalized.json # deterministic cleanup such as shoe pair groups
vlm/vlm_items.json                        # VLM item labels/descriptions
merged/items_merged.json                  # training-facing join of detector + VLM fields
preview/vlm_items_preview.jpg             # optional QA only, produced with --save-preview
```

Training should use the raw image plus JSON/NPY artifacts, not the preview overlay image.

The merge strategy should stay conservative:

- Detector boxes/masks are the stable spatial source of truth.
- VLM fills fashion labels, descriptions, gender presentation, image type, and missing visible item warnings.
- Deterministic postprocessing handles pair items such as left/right shoes before VLM merge.
- VLM outputs never overwrite raw segmentation; they create a separate annotation layer.

Training loop test:

```text
python -m pipeline.export_dataset --db data/e2e_scraper.db --output data/e2e_dataset --min-per-vibe 1
python -m pipeline.train.extract_embedding_pairs --dataset-dir data/e2e_dataset --split train --output data/e2e_dataset/train_pairs.jsonl --model-name hf-hub:Marqo/marqo-fashionCLIP
python -m pipeline.train.train_vibe_head --train-jsonl data/e2e_dataset/train_pairs.jsonl --output data/e2e_dataset/vibe_head.pt --epochs 3 --batch-size 8
```

Result:

```text
14 train rows -> 28 embedding pairs
loss: 1.0956 -> 1.0006 -> 0.8854
```

## Required Next Build Step

Implement one production-grade acquisition path:

1. SerpAPI Google Images if `SERPAPI_KEY` is available.
2. DataForSEO Google Images if credentials are available.
3. Curated fashion/editorial domain scraper if no paid API is allowed.

Then run:

```text
50 candidates x 5 vibes -> VLM description -> human review -> export
```

No model training should start before there are approved examples.
