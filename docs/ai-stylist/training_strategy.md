# Vibe AI - Training Strategy

> Updated: 2026-05-26

## Key Decision

Do not collapse every fashion problem into one generic compatibility score.

Vibe needs three related but different tasks:

1. **Item/style fit**
   - Question: does this item fit `old_money`?
   - Example: loafers fit old-money; neon running shoes usually do not.
2. **Outfit/style fit**
   - Question: does this full outfit or Pinterest collage fit `old_money`?
   - This is the main product task for scraped Pinterest images.
3. **Item-together compatibility**
   - Question: do these items work together regardless of vibe?
   - This is closer to Polyvore/FashionVC style compatibility.

The first model should optimize task 2, not task 3. Pinterest images are usually already styled outfits/collages. Their internal items are weakly compatible because a human or curator assembled them, but the stronger label is:

```text
this outfit/collage fits this requested vibe
```

## Recommended Model Shape

### Shared frozen backbone

Use Marqo FashionCLIP first:

```text
image/item crop -> image embedding
vibe text/description -> text embedding
```

### Head A - Style Fit Head

```text
image_or_outfit_embedding + vibe_embedding -> compatible | non-compatible | uncertain
```

This is the current implemented mini loop.

### Head B - Outfit Compatibility Head

```text
item_embeddings_set -> compatible | non-compatible
```

Use later with:

- Polyvore positives/negatives,
- Pinterest item crops from the same approved outfit as weak positives,
- mismatched items from other vibes/categories as negatives,
- hard negatives mined by nearest neighbors.

### Head C - Taxonomy/Gender Auxiliary Heads

```text
image_or_crop_embedding -> category / attributes / gender_presentation
```

These are auxiliary. They help structure the data but should not become the main success metric.

## Two Training Views To Run Now

### View 1 - Full Image Style Fit

```text
Pinterest old_money full image -> compatible with old_money
same full image -> non-compatible with a sampled different vibe
```

This is the fast baseline. It answers whether the whole image/collage visually expresses the requested vibe.

### View 2 - Item Set Style Fit

```text
Pinterest old_money image -> VLM/segmentation extracts items
extracted item set together -> compatible with old_money
same extracted item set together -> non-compatible with sampled different vibe
```

This is closer to the product logic: not just "the pixels look old-money", but "the visible items together form an old-money outfit."

For now item sets come from VLM extraction. Once segmentation boxes/masks are added, the same view should use actual item crops and crop embeddings.

## How Compatibility Is Currently Learned

Current implemented v0:

```text
approved full image/collage + reviewed vibe = compatible
same image + random other vibe = non-compatible
```

This means the current model learns **outfit/image-to-vibe fit**, not whether individual items in the outfit match each other.

This is the right first step because our product asks:

```text
does this candidate match the requested vibe?
```

## How To Add Item Compatibility

After item extraction/segmentation:

1. Use VLM/taxonomy to list visible items.
2. Use segmentation to crop item regions.
3. Treat crops from the same approved outfit as weak compatible pairs.
4. Mine negative pairs:
   - same category replacement from different vibe,
   - visually similar but stylistically different item,
   - random easy negatives.
5. Train a separate item compatibility head.
6. Combine scores:

```text
final_score =
  0.55 * outfit_style_fit
  + 0.25 * pooled_item_style_fit
  + 0.20 * item_together_compatibility
```

Weights are placeholders and should be learned/calibrated later.

## Losses To Prepare

| Technique | Use |
|---|---|
| Cross entropy | Style fit classifier: compatible/non-compatible/uncertain. |
| Supervised contrastive loss | Pull same-vibe examples together, push different vibes apart. |
| Triplet loss | Anchor outfit, same-vibe positive, hard other-vibe negative. |
| BPR/ranking loss | Rank compatible item/outfit above incompatible alternatives. |
| Multi-task loss | Style fit + taxonomy + gender presentation auxiliary heads. |
| Hard negative mining | Essential for close labels like `old_money` vs `preppy` vs `quiet_luxury`. |

## Hard Negative Plan

Hard negatives should come from:

- ambiguous vibe pairs in `vibes.yaml`,
- nearest neighbors in FashionCLIP/FashionSigLIP space from different vibes,
- VLM disagreement cases,
- human relabels,
- same garment category but wrong vibe.

Examples:

- `old_money` vs `preppy`
- `old_money` vs `quiet_luxury`
- `techwear` vs `streetwear`
- `clean_girl` vs `minimalist`

## Segmentation Plan

V1:

- Use VLM item extraction.
- Store `items_json`, `taxonomy_json`, `gender_presentation`.
- No masks yet.

V2:

- Add segmentation/crop extraction.
- Current working local path:
  - OWLv2 finds open-vocabulary item boxes.
  - Ultralytics SAM2.1 creates masks from those boxes.
  - `fashn-ai/fashn-human-parser` creates fashion-domain semantic masks for taxonomy cleanup.
- Current code:
  - `pipeline/segmentation/zero_shot_item_boxes.py`
  - `pipeline/segmentation/sam2_mask_preview.py`
  - `pipeline/segmentation/fashion_parser_preview.py`

V3:

- Train item-crop style fit and item-together compatibility heads.

## Sources

- Learning to Match on Graph for Fashion Compatibility Modeling: https://ojs.aaai.org/index.php/AAAI/article/view/5362
- OutfitTransformer: https://huggingface.co/papers/2204.04812
- Fashion Outfit Complementary Item Retrieval: https://openaccess.thecvf.com/content_CVPR_2020/papers/Lin_Fashion_Outfit_Complementary_Item_Retrieval_CVPR_2020_paper.pdf
- Learning fashion compatibility across categories with deep multimodal neural networks: https://doi.org/10.1016/j.neucom.2018.06.098
- VICTOR fashion incompatibility detection: https://doi.org/10.1016/j.jvcir.2022.103627
- Hard negative samples for multimodal contrastive learning: https://huggingface.co/papers/2403.02875
