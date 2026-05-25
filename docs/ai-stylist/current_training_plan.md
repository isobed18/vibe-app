# Current Training Plan

## Immediate Goal

Train a first style-aware model from the scraped Pinterest-style data without starting with the full segmentation/VLM stack as a hard dependency.

The current raw scrape contains roughly 40k images across vibe folders. The folder name is treated as a weak positive style label:

- image in `data/raw/old_money` => compatible with `old_money`
- image in `data/raw/streetwear` => compatible with `streetwear`
- negatives are sampled from other vibe folders

This is noisy, but it is enough for a first baseline.

## Split

Use a stratified split by vibe:

- `train`: 80%
- `val`: 10%
- `test`: 10%

Generated with:

```powershell
python -m pipeline.train.create_vibe_splits --raw-root data\raw --output-dir data\splits\vibe_full_image_v1 --min-per-vibe 30
```

This writes JSONL manifests only. It does not copy images.

## Backbone Decision

Start with `Marqo/marqo-fashionSigLIP` and keep `Marqo/marqo-fashionCLIP` as a direct baseline.

Reason:

- Both are fashion-domain multimodal embedding models.
- Both are intended for product search/recommendation embeddings.
- They were trained with fashion metadata such as descriptions, categories, colors, materials, keywords, and fine details.
- They are not outfit-compatibility models, but they are strong fashion feature extractors.

Important limitation:

These models are primarily trained/evaluated on fashion product retrieval and category/product matching. Our scrape is mostly full outfit photos, often person-in-scene images. So the first full-image run is a baseline, not the final architecture.

## Baseline 1: Full Image Style Fit

Input:

- full scraped image
- vibe text label

Training:

- freeze the backbone
- extract image embedding
- extract text/vibe embedding
- train a small head for `compatible / non_compatible`

Positive:

- same image and its folder vibe

Negatives:

- random other vibes
- hard negatives from nearby/confusable vibes later

Use this only if validation shows the backbone can read the full outfit image well enough. If it mostly learns background, pose, gender, or Pinterest artifact bias, move to Baseline 2.

## Baseline 2: Segmented Item-Set Style Fit

Input:

- segmentation detections for one outfit image
- item crops embedded by the same fashion backbone
- vibe text embedding

Aggregation:

- encode each visible item crop
- pool item embeddings with mean/max/attention
- concatenate pooled item-set embedding with vibe embedding
- train style compatibility head

Why this may be better:

- Fashion backbones are more naturally aligned with clean product/item images than full outfit street photos.
- It reduces background and pose leakage.
- It lets the model learn "these items together fit this vibe" instead of only "this whole photo resembles this vibe".

## VLM Role

VLM is optional for training v1.

Use it for:

- item taxonomy and gender metadata
- filtering bad segmentation detections
- descriptions for later text distillation
- QA reports

Do not make VLM descriptions mandatory for the first baseline training loop.

## Current VLM Prompt Decision

For item annotation, the best prompt input mode is:

`full_boxed_crop_sheet`

It sends:

- original full image
- full image with numbered boxes
- numbered crop sheet

Descriptions must be visual only. The VLM prompt now forbids styling advice such as "ideal for pairing", "suitable for", or "completes the outfit".

## Stop Condition For Baseline 1

If full-image style fit has weak validation behavior, do not over-optimize it. Move directly to segmented item-set training.

The likely final direction is:

1. fashion backbone item embeddings
2. item-set aggregation
3. style compatibility head
4. later compatibility head for wardrobe/outfit recommendation

## References Checked

- Marqo FashionCLIP model card: https://huggingface.co/Marqo/marqo-fashionCLIP
- Marqo FashionSigLIP model card: https://huggingface.co/Marqo/marqo-fashionSigLIP
- Marqo fashion model overview: https://www.marqo.ai/blog/search-model-for-fashion
- FashionCLIP paper: https://www.nature.com/articles/s41598-022-23052-9
- GLAMI-1M dataset paper: https://arxiv.org/abs/2211.14451
