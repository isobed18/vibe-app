# Vibe AI - System Architecture

> Last updated: 2026-05-19

## Overview

Vibe's AI system is now centered on **vibe-conditioned style understanding**.

The system should answer:

```text
Does this image or outfit fit this requested vibe?
```

It should not try to learn one global, objective fashion compatibility rule. Fashion is subjective; the more learnable structure is the relationship between:

- the app's vibe taxonomy,
- human-reviewed visual examples,
- semantic descriptions,
- and user taste signals.

---

## Architecture

```text
Vibe taxonomy
  -> dataset/source discovery
  -> candidate scraping
  -> dedup + quality filters
  -> optional local VLM prelabel/description
  -> Telegram human review
  -> approved vibe dataset
  -> hard negative mining
  -> multimodal vibe model training
  -> ai-service scoring/recommendation
  -> user feedback loop
```

---

## Components

### 1. Vibe Taxonomy

Path:

```text
pipeline/taxonomy/vibes.yaml
```

Each vibe defines:
- `id`
- `display_name`
- positive cues
- negative cues
- ambiguous neighboring vibes
- scrape query templates

The taxonomy is the product language. Training labels should follow it, not random web tags.

### 2. Candidate Acquisition

Path:

```text
pipeline/scraper/
```

Target sources:

| Source | Purpose |
|---|---|
| Pinterest-style boards/search | Primary high-density vibe image discovery. |
| Google Images provider | Broad candidate discovery with careful filtering. |
| Fashion/editorial sites | Higher-quality visual references and captions. |
| Brand/lookbook pages | Outfit composition and product metadata. |
| Existing datasets | Supplemental categories, attributes, segmentation, and compatibility baselines. |

All scraped images enter the same candidate DB and must be reviewed before training.

Generic no-key search fallbacks are audit/probe tools. Production collection should use controlled providers, allowed sources, or curated datasets, then pass through review.

### 3. Candidate DB + Dedup

Path:

```text
pipeline/scraper/db.py
pipeline/scraper/dedup.py
```

The DB stores source provenance, proposed label, final human label, review status, pHash, and optional description.

Near-duplicate images should be blocked before Telegram review.

### 4. Local VLM Prelabeler

Path:

```text
pipeline/vlm/
```

The VLM is optional for v1 but recommended.

Roles:
- Reject obvious junk before humans see it.
- Suggest likely vibe labels.
- Produce short descriptions.
- Suggest clothing type.

The VLM does not become the source of truth. Human review does.

### 5. Telegram Review Layer

Path:

```text
pipeline/telegram/
```

Human reviewer actions:
- Approve.
- Reject.
- Relabel.
- Mark ambiguous.
- Edit description.

This is the quality gate that prevents random or mislabeled scraped images from poisoning the dataset.

### 6. Dataset Export

Path:

```text
pipeline/export_dataset.py
dataset/vibe_v*/
```

Export approved data as JSONL:

```json
{
  "image_path": "images/abc.jpg",
  "vibe": "old_money",
  "label": 1,
  "description": "tailored navy blazer, white shirt, classic loafers",
  "source": "pinterest",
  "review_status": "approved"
}
```

Ambiguous rows are stored separately and excluded from v1 training.

### 7. Training

Path:

```text
pipeline/train/
```

Recommended first model:

```text
image + vibe text -> compatible | non-compatible | uncertain
```

Use a CLIP/SigLIP/OpenCLIP/FashionCLIP-style backbone as the multimodal base, but train a Vibe-specific head/projection with human-reviewed data.

Training stages:
1. V0 image-to-vibe classifier from reviewed scrape labels.
2. Convert to vibe compatibility via requested-vibe matching.
3. Hard negative mining and review.
4. Binary vibe-conditioned classifier.
5. Supervised contrastive fine-tuning.
6. Outfit-level pooling for multi-item or video-frame inputs.

### 8. AI Service Integration

The current `ai-service` remains rule-based until a measured model is ready.

Target endpoints:

```text
POST /ai/vibe-score
POST /ai/embed-item
GET  /ai/recommendations?vibe=old_money
```

The model must fail gracefully:
- no weights -> fallback to tag/Jaccard recommender
- low confidence -> return `uncertain`
- response includes model version

---

## Evaluation

Promotion requires:
- per-vibe F1 / AUC
- confusion matrix across vibes
- hard-negative accuracy
- text-to-image retrieval top-K human check
- regression check against Polyvore/legacy compatibility benchmarks

Polyvore is a useful baseline, but it is not the north-star metric.

---

## Design Decision

The previous FashionCLIP + Polyvore direction is preserved as a baseline attempt. It should not be deleted, but future work should not optimize only for generic compatibility. The product goal is vibe fit and user taste alignment.
