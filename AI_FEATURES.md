# Vibe App - AI Features Guide

> AI recommendation and style-understanding plan. Read `PROJECT_OVERVIEW.md` first, then `TASKS_AI.md` for the work queue.

---

## Strategic Direction

We are not building a generic fashion compatibility model.

Fashion compatibility is subjective. A single global rule like "these two items match" is weak because it changes by user taste, culture, trend, context, and intended aesthetic. The tractable problem for Vibe is narrower and stronger:

**Goal**: build a style-aware model that can decide whether an image or outfit is compatible with a requested **vibe**.

Examples:
- "Does this outfit fit old money?"
- "Is this item compatible with dark academia?"
- "Which candidate is the least compatible with clean girl?"
- "Given this user's taste history, which vibe labels are becoming personal positives?"

The model must learn both:
- **Visual fit**: silhouette, garment type, color palette, texture, styling, outfit composition.
- **Semantic fit**: vibe keywords, descriptions, local fashion language, and human explanations.

The output should support compatible / non-compatible decisions conditioned on a style label, not one universal compatibility score.

---

## Decision Notes

### Why Polyvore + FashionCLIP was not enough

The repository already tried FashionCLIP + Polyvore fine-tuning. Polyvore has outfit descriptions and user-created compatible/non-compatible data, but the result was not satisfying for the product goal.

The likely reason: Polyvore compatibility is mostly **outfit co-occurrence compatibility**, not **vibe-conditioned style understanding**. It helps with "does this top go with this bottom?" but it does not reliably answer "does this outfit express old money, techwear, y2k, or clean girl?"

FashionCLIP is useful for retrieval and text-image alignment, but it often stays too close to surface semantics such as item type, color, or common product tags. We should keep CLIP-like models as a component, not treat them as the full answer.

### What changes now

The main training signal becomes:

```text
(image or outfit, vibe label, optional description) -> compatible | non-compatible | uncertain
```

That means the dataset must contain:
- Positive examples for each vibe.
- Hard negative examples that are visually close but stylistically wrong.
- Human-reviewed labels.
- Text descriptions that explain why an image does or does not fit a vibe.

---

## Target Pipeline

```
Vibe taxonomy
    -> Source discovery
    -> Scrape/download candidates
    -> Deduplicate + quality filters
    -> Telegram human review
    -> Optional local VLM pre-label/description
    -> Dataset export
    -> Multimodal training
    -> Evaluation by vibe
    -> AI service integration
```

## Current Implementation Snapshot

As of the current branch, the app has a development video vibe-check pipeline:

- The mobile app submits an outfit video.
- AI review sends that video to `/ai/video-vibe-check`.
- The pipeline samples 3 frames from the middle of the video.
- Each frame is processed with `fashn-ai/fashn-human-parser` foreground masking and Gaussian-noise background before the visual classifier sees it.
- The FashionSigLIP classifier returns style/group predictions only.
- The VLM receives the 3 video frames in one request and returns one overall score/explanation against the requested vibe.

For the next product iteration, VLM scoring can be used directly. More model training is not required before simplifying the app flow and testing weekly vibe-check matchmaking.

Detailed handoff:

- `docs/AI_VIDEO_REVIEW_PIPELINE.md`
- `docs/PRODUCT_SIMPLIFICATION_PLAN.md`
- `docs/AI_HANDOFF.md`

### Phase 0 - Vibe Taxonomy

Define the first version of the app's style language. These are "vibe" labels, not generic product categories.

| Tier | Vibes |
|---|---|
| Core | streetwear, old_money, dark_academia, techwear, clean_girl |
| Expansion | quiet_luxury, gorpcore, y2k, preppy, cottagecore |
| Later | bohemian, minimalist, maximalist, coastal_grandmother, mob_wife |

Each vibe needs a short definition file:

```yaml
id: old_money
display_name: Old Money
positive_cues:
  - tailored pieces
  - restrained palette
  - classic knitwear
negative_cues:
  - loud logos
  - heavily distressed streetwear
  - neon clubwear
ambiguous_with:
  - quiet_luxury
  - preppy
```

This taxonomy matters because labels without definitions drift quickly.

### Phase 1 - Data Acquisition

Sources should be prioritized by visual quality and relevance to style labels.

| Source | Role | Notes |
|---|---|---|
| Pinterest | Primary discovery source | Strong style boards, high vibe density, requires careful scraping and approval. |
| Google Images | Broad candidate discovery | Use query templates and strict review because noise is high. |
| Fashion/editorial sites | High-quality reference data | Vogue, Who What Wear, Hypebeast, Highsnobiety, lookbooks, brand editorials when allowed. |
| Brand/lookbook pages | Structured garment/outfit data | Zara, H&M, Uniqlo, SSENSE, etc. Useful for outfit composition and product metadata. |
| Open datasets | Supplemental supervision | Use for attributes, segmentation, and compatibility baselines, not as the main style truth. |

### Phase 2 - Human-in-the-loop Telegram Layer

Every scraped candidate enters a review queue before training.

Reviewer sees:
- Image.
- Proposed vibe label.
- Source URL/domain.
- Optional local VLM description.
- Optional VLM suggested labels.

Reviewer actions:
- Approve.
- Reject.
- Relabel to another vibe.
- Mark as ambiguous.
- Edit description.
- Add clothing type if needed.

Store both original and final labels:

```sql
CREATE TABLE images (
    id TEXT PRIMARY KEY,
    url TEXT UNIQUE,
    local_path TEXT,
    source TEXT,
    source_query TEXT,
    proposed_vibe TEXT,
    final_vibe TEXT,
    status TEXT DEFAULT 'pending',
    description TEXT,
    clothing_type TEXT,
    phash TEXT,
    reviewed_by TEXT,
    reviewed_at TEXT,
    created_at TEXT
);
```

Approved images are positives for `final_vibe`. Rejected images can become negatives only if the reviewer marks why they are wrong; blind rejects should not be used as strong negatives.

No-key generic image search fallbacks are only probe tools. If a provider returns random or unrelated images, those records stay pending/rejected and must not enter training exports.

### Phase 3 - Local VLM / LLM Decision

LLM/VLM integration is not mandatory for the first dataset pass, but it is likely valuable.

For the current project timeline, using a local VLM directly for scoring and explanation is acceptable inside this project. It can answer "does this outfit fit this vibe?" fast enough for a first product loop while the reviewed dataset and smaller distilled model are still being built. Long term, the stronger path is still to train a style-aware FashionCLIP/FashionSigLIP-based model from scraped, segmented, reviewed, and VLM-described examples.

Recommended use:
- A local vision model pre-filters obvious junk.
- It writes short descriptions: "black oversized cargo outfit, technical jacket, monochrome palette".
- It suggests likely vibe labels and confidence.
- Human reviewer approves, edits, or rejects.

This creates knowledge distillation data:

```text
image -> human-approved vibe label
image -> human-edited natural language description
image + vibe -> compatible/non-compatible explanation
```

Later, a smaller CLIP/SigLIP-style model can learn from these descriptions and labels.

### Phase 4 - Model Strategy

Use a multimodal, vibe-conditioned architecture rather than a pair-only outfit model.

### Minimum baseline without VLM

The first useful model should not wait for a perfect VLM or expert fashion reviewers.

Base assumptions:
- Scraper proposes the vibe from the search query.
- Human review only checks: "is this actually a fashion image and not completely unrelated?"
- Human can reject junk or relabel obvious misses, but does not need to write descriptions.
- VLM descriptions are optional and can be added later.

Training v0:
1. Approved images become positive examples for their reviewed vibe.
2. Random images from distant vibes become easy negatives.
3. Nearest-neighbor images from ambiguous vibes become hard negatives after a second review pass.
4. Train `image -> vibe class` first to prove that style labels are learnable.
5. Convert that into `image + vibe -> compatible/non-compatible` by scoring whether the requested vibe matches the predicted/retrieved vibe neighborhood.

This baseline is intentionally simple. It answers: "Can our scraped + reviewed style keyword data produce a model that separates old_money from techwear/streetwear/etc. better than zero-shot CLIP?"

Baseline path:
1. Start with a strong image-text model backbone such as SigLIP, OpenCLIP, FashionCLIP variant, or EVA-CLIP if hardware allows.
2. Train a projection/head for vibe-conditioned binary classification:
   - input: image embedding + text/vibe embedding
   - output: compatible, non-compatible, uncertain
3. Train with supervised contrastive loss so same-vibe examples cluster while hard negatives separate.
4. Add outfit-level pooling for multiple images/items.

Important: CLIP-based does not mean "use zero-shot CLIP and stop." It means use a multimodal backbone, then fine-tune or distill on our human-reviewed vibe dataset.

### Phase 5 - Hard Negatives

Hard negatives are central.

For each vibe:
- Positive: approved examples for that vibe.
- Easy negative: random examples from distant vibes.
- Hard negative: visually similar images from a different vibe.
- Human negative: reviewer says "not this vibe" and optionally chooses the correct vibe.

Examples:
- `old_money` vs `quiet_luxury`: visually close, semantic difference matters.
- `techwear` vs `streetwear`: black outfit overlap, function/detail difference matters.
- `clean_girl` vs `minimalist`: close palette, different styling cues.

Do not build negatives only from item category mismatch. A shoe and a coat are different structures, not necessarily different style.

### Phase 6 - Evaluation

Evaluation must match the product goal.

Metrics:
- Per-vibe binary AUC / F1.
- Confusion matrix across vibes.
- Hard-negative accuracy.
- Retrieval: given a vibe text, do top K results fit the vibe?
- Human spot check: 50 random predictions per release.
- User-feedback proxy after launch: superlike/save rate by predicted vibe.

Do not promote a model only because generic compatibility improved on Polyvore. Polyvore remains a regression benchmark, not the north star.

---

## Candidate External Datasets

Use these as supplemental sources:

| Dataset | Best use |
|---|---|
| Polyvore Outfits | Compatibility baseline, FITB, regression checks. |
| Fashionpedia | Clothing segmentation and fine-grained attributes. |
| DeepFashion / DeepFashion Multimodal | Category and attribute grounding; not style/vibe supervision. |
| Pinterest Fashion Compatibility style datasets, if license allows | Scene-product compatibility and richer real-world visuals. |

Before use, verify license, image availability, and whether the annotations actually map to Vibe's style labels.

---

## Current AI Service State

The `ai-service` (`:8004`) currently runs a rule-based recommender. It is a placeholder and should stay until the first vibe-aware model is measurable.

Current behavior:
- Swipe feed.
- Swipe actions.
- Swipe stats.
- Style profile from tags.
- Jaccard tag-similarity recommendations.

The replacement should be incremental:
1. Keep tag-based recommendations as fallback.
2. Add an internal endpoint for embedding images/items.
3. Add vibe-conditioned scoring.
4. Use the model only when confidence is high.
5. Log human/user feedback for the next training cycle.

---

## File Reference - New Pipeline Target

```
pipeline/
├── taxonomy/
│   └── vibes.yaml
├── scraper/
│   ├── pinterest_scraper.py
│   ├── google_images_scraper.py
│   ├── style_image_scraper.py
│   ├── fashion_site_scraper.py
│   ├── dataset_downloader.py
│   ├── dedup.py
│   └── db.py
├── telegram/
│   ├── bot.py
│   └── keyboards.py
├── vlm/
│   ├── describe_image.py
│   ├── prelabel.py
│   └── prompts/
├── export_dataset.py
├── train/
│   ├── train_vibe_classifier.py
│   ├── train_contrastive.py
│   ├── mine_hard_negatives.py
│   └── evaluate_vibes.py
└── requirements.txt
```

---

## Environment Variables

```bash
# Telegram approval bot
TELEGRAM_BOT_TOKEN=
TELEGRAM_APPROVAL_CHAT_ID=

# Google Images via SerpAPI or another compliant provider
SERPAPI_KEY=

# Optional local VLM
OLLAMA_HOST=http://localhost:11434
VLM_MODEL=qwen2.5-vl:7b
```
