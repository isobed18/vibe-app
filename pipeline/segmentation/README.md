# Segmentation Path

Vibe needs item-level signals, so full-image labels are not enough.

## V1

Use VLM item extraction:

- `items_json`
- `taxonomy_json`
- `gender_presentation`

This is already implemented and lets us train item-set style fit.

## V2

Use open-vocabulary boxes/crops before full masks:

```text
python -m pipeline.segmentation.zero_shot_item_boxes --image path/to/outfit.jpg
```

This uses OWLv2 to detect item boxes and save crops. These crops can feed item-style and item-together compatibility heads.

## V3

Add mask-level segmentation. Two local paths now work on Windows:

### Prompted SAM2 masks

```text
python -m pipeline.segmentation.sam2_mask_preview --root data/raw --vibe y2k --output-dir data/mask_preview/y2k
```

This uses OWLv2 for item boxes, cleans duplicate boxes, then sends the boxes into
Ultralytics SAM2.1 (`sam2.1_t.pt`) to create mask previews. It is generic but
gives sharper item boundaries than boxes alone.

### Fashion semantic masks

```text
python -m pipeline.segmentation.fashion_parser_preview --root data/raw --vibe y2k --output-dir data/fashion_parser_preview/y2k
```

This uses `fashn-ai/fashn-human-parser`, a fashion/human-parsing model that
returns clothing classes such as top, skirt, pants, shoes, glasses, and bags.
It is less prompt-flexible than SAM2 but much closer to our taxonomy.

## Current Recommendation

Use both:

- OWLv2 + SAM2 for sharp object masks and crop extraction.
- FASHN/SCHP-style human parsing for taxonomy cleanup and domain-gap reduction.

SAM2 is the better cutter. Fashion parsing is the better clothing labeler.
