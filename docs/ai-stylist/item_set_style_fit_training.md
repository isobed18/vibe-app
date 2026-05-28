# Item-Set Style Fit Training

Date: 2026-05-28

## Goal

Train an item-based model that answers:

```text
Do these extracted clothing/accessory items fit the requested style group?
```

This is different from whole-image vibe classification. The input is the set of FASHN item-region crops from an outfit, not the original full image.

## Data

Source:

```text
data/processed/fashn_item_regions_v1
data/splits/fashn_item_regions_v1
```

Embedding export:

```bash
python -m pipeline.train.extract_item_region_embeddings \
  --splits-dir data/splits/fashn_item_regions_v1 \
  --output-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --groups-yaml pipeline/taxonomy/vibe_groups_v2.yaml \
  --batch-size 256 \
  --num-workers 4 \
  --min-items 2 \
  --min-pixel-ratio 0.001
```

Only clothing/accessory labels are used for training. These human/body labels are excluded:

```text
background, face, hair, arms, arm, hands, hand, legs, leg, torso, skin, neck
```

They remain in the original metadata but are not embedded and not used by the model.

Exported item-region embeddings:

| Split | Outfits | Clothing/accessory item regions |
|---|---:|---:|
| train | 31,933 | 124,428 |
| val | 4,004 | 15,502 |
| test | 3,926 | 15,204 |

Most common labels:

```text
top, feet, pants, bag, belt, glasses, hat, dress, skirt, scarf, jewelry
```

`feet` is currently kept because the FASHN parser uses it for the lower-foot/shoe region. If this proves noisy, split it later into a stricter shoe detector or VLM-refined item label.

## Model

Script:

```text
pipeline/train/train_item_set_style_fit.py
```

The model is a binary target-conditioned head:

```text
mean pooled item-region embeddings + learned target-style embedding -> compatible / not compatible
```

The target style embedding is learned from group IDs. It does not use vibe text, VLM descriptions, or semantic prompt embeddings.

## Negative Modes

### 1. Cross-style negatives only

Training samples:

- Positive: item set from outfit A with outfit A's style group.
- Negative: item set from outfit A with a different target style group.

Command:

```bash
python -m pipeline.train.train_item_set_style_fit \
  --embedding-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --groups-yaml pipeline/taxonomy/vibe_groups_v2.yaml \
  --output-dir models/item_set_style_fit_cross_negative_v1 \
  --epochs 50 \
  --patience 8 \
  --batch-size 2048 \
  --negatives-per-positive 1 \
  --min-items 2
```

Result:

| Metric | Test |
|---|---:|
| ROC-AUC | 0.9308 |
| Average precision | 0.9276 |
| F1 @ 0.5 | 0.8554 |
| Balanced accuracy @ 0.5 | 0.8511 |

By sample type:

| Type | Mean score | Accuracy @ 0.5 |
|---|---:|---:|
| positive | 0.8206 | 0.8808 |
| cross-style negative | 0.2133 | 0.8214 |

### 2. Cross-style + item intrusion negatives

Training samples:

- Positive: item set from outfit A with outfit A's style group.
- Cross-style negative: item set from outfit A with a different target style group.
- Intrusion negative: item set from outfit A, but one item is replaced by an item from another style group; target remains outfit A's original style group.

Command:

```bash
python -m pipeline.train.train_item_set_style_fit \
  --embedding-dir data/embeddings/fashionsiglip_item_regions_v1 \
  --groups-yaml pipeline/taxonomy/vibe_groups_v2.yaml \
  --output-dir models/item_set_style_fit_intrusion_negative_v1 \
  --epochs 50 \
  --patience 8 \
  --batch-size 2048 \
  --negatives-per-positive 1 \
  --intrusion-negatives \
  --intrusion-per-positive 1 \
  --min-items 2
```

Result:

| Metric | Test |
|---|---:|
| ROC-AUC | 0.8711 |
| Average precision | 0.7640 |
| F1 @ 0.5 | 0.6923 |
| Balanced accuracy @ 0.5 | 0.7685 |

By sample type:

| Type | Mean score | Accuracy @ 0.5 |
|---|---:|---:|
| positive | 0.6251 | 0.6643 |
| cross-style negative | 0.1324 | 0.9065 |
| intrusion negative | 0.2107 | 0.8388 |

## Interpretation

The cross-style-only model is strong when the question is "does this item set belong to this target style group?"

The intrusion model is harder and more product-relevant for outfit integrity. It learns to reject item sets where one item from another vibe is inserted, but it also becomes more conservative on positives. That tradeoff is visible in the lower positive accuracy.

For product use, keep both:

- Cross-style model: style matching / retrieval sanity check.
- Intrusion model: stricter item-set compatibility check.

## WSL / vmmemWSL Note

High `vmmemWSL` CPU was caused by an active `ollama runner` process inside WSL:

```text
ollama runner ... 445% CPU
```

The runner was stopped with root privileges. After that, only `ollama serve` remained idle and WSL CPU usage dropped. If this happens again:

```bash
wsl -e sh -lc "ps -eo pid,ppid,pcpu,pmem,comm,args --sort=-pcpu | head"
wsl -u root -e sh -lc "pkill -f 'ollama runner' || true"
```

Use `ollama stop <model>` first when possible; if the runner is owned by root/systemd inside WSL, use the root WSL command.

## Next

- Evaluate the cross-style model on an intrusion test set to quantify how much it misses item swaps.
- Try attention pooling instead of mean pooling.
- Add category-aware intrusion: replace top with top, pants with pants, shoes with shoes. Current intrusion can be too easy if the swapped label/category is very different.
- Add VLM-refined labels later; current training uses only FASHN parser labels and crop embeddings.
