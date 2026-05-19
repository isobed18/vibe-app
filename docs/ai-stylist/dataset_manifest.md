# VIBE-AI - Dataset Manifest

> Last updated: 2026-05-19
> Purpose: living inventory of data sources for vibe-aware style training.

---

## Dataset Strategy

The main dataset we need does not exist yet in the exact form Vibe needs.

Target training row:

```text
image or outfit + vibe label + optional description -> compatible / non-compatible / uncertain
```

Existing fashion datasets can help with attributes, segmentation, retrieval, or generic compatibility, but they should not be treated as the final style truth.

---

## Dataset Decision Table

| Dataset / Source | Status | Use | Decision |
|---|---|---|---|
| Human-reviewed Vibe dataset | To build | Primary supervision for vibe compatibility. | Required |
| Polyvore Outfits | Available baseline | Compatibility/FITB regression check. | Use as baseline only |
| Fashionpedia | Candidate | Segmentation and fine-grained apparel attributes. | Evaluate/download if license fits |
| DeepFashion / DeepFashion Multimodal | Candidate | Attribute/category grounding and descriptions. | Evaluate/download if accessible |
| Pinterest-style sources | To scrape | High-density vibe examples. | Primary candidate source, human review required |
| Google Images provider | To scrape | Broad candidate discovery. | Use with strict filters and review |
| Fashion/editorial/lookbook sites | To scrape | High-quality outfit references. | Use where allowed |

---

## 1. Human-reviewed Vibe Dataset

### Target

| Field | Target |
|---|---|
| Vibes in v1 | 10 |
| Approved positives per vibe | 300-500 minimum |
| Hard negatives per vibe | 100-300 minimum |
| Descriptions | Human-edited or VLM-generated + human-approved |
| Review layer | Telegram |

### V1 Labels

```text
streetwear
old_money
dark_academia
techwear
clean_girl
quiet_luxury
gorpcore
y2k
preppy
cottagecore
```

### Export Format

```text
dataset/vibe_v1/
├── images/
├── train.jsonl
├── valid.jsonl
├── test.jsonl
├── ambiguous.jsonl
└── manifest.json
```

---

## 2. Polyvore Outfits

### Summary

| Field | Value |
|---|---|
| Source | Academic/user-created outfit dataset |
| Best use | Generic compatibility baseline |
| Limitation | Not designed for vibe-conditioned style labels |
| Existing repo use | Prior FashionCLIP + Polyvore experiment |

### Decision

Use Polyvore for:
- sanity checks,
- outfit compatibility regression,
- category/type-aware training references,
- comparison against the old approach.

Do not use Polyvore as the main success metric for Vibe AI.

---

## 3. Fashionpedia

### Summary

Fashionpedia is useful for:
- garment segmentation,
- category detection,
- fine-grained attributes.

### Decision

Evaluate as a helper dataset for:
- clothing type labels,
- attribute extraction,
- segmentation-assisted preprocessing.

It does not directly solve vibe compatibility.

---

## 4. DeepFashion / DeepFashion Multimodal

### Summary

Useful for:
- category labels,
- attributes such as fabric/texture/shape,
- text metadata where available.

### Decision

Evaluate after the Vibe taxonomy is defined. Use only if licensing and image availability are clear.

Important: DeepFashion is not a style/vibe dataset for our goal. It can help normalize taxonomy, categories, and attributes, but it should not be used as the main label source for `old_money`, `techwear`, `clean_girl`, etc.

---

## 5. Scraped Candidate Data

### Candidate DB Fields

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

### Quality Gates

Before training:

- Minimum approved count per vibe.
- pHash deduplication.
- Human approval via Telegram.
- Source URL retained.
- VLM descriptions human-accepted or human-edited.
- Hard negatives reviewed before use as strong negatives.
- Ambiguous rows excluded from v1 supervised training.

---

## Data Pipeline Status

```text
[taxonomy] -> [source discovery] -> [scrape] -> [dedup] -> [VLM prelabel optional] -> [Telegram review] -> [export] -> [train] -> [evaluate]
```

Current status: taxonomy and source plan need implementation.
