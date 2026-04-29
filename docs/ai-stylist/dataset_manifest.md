# 📦 VIBE-AI — Dataset Manifest

> **Agent**: VIBE-AI (AI Stylist Engineer)  
> **Last Updated**: 2026-04-08  
> **Purpose**: Living inventory of all datasets — source data, scraped data, labeled data, training splits.  

---

## Dataset Overview

| Dataset | Items | Pairs | Status | Path |
|---|---|---|---|---|
| Polyvore Outfits (baseline) | ~250,000 | ~500,000 | ✅ Available | `data/polyvore_outfits/` |
| Zara Scrape | 0 | 0 | ⬜ Not started | `data/brand_scrapes/zara/` |
| H&M Scrape | 0 | 0 | ⬜ Not started | `data/brand_scrapes/hm/` |
| Uniqlo Scrape | 0 | 0 | ⬜ Not started | `data/brand_scrapes/uniqlo/` |

**Total available for training**: ~250,000 items, ~500,000 compatibility pairs (Polyvore only)

---

## 1. Polyvore Outfits (Baseline)

### Summary
| Field | Value |
|---|---|
| Source | Academic dataset (public) |
| Total Items | ~250,000 |
| Categories | 11 (tops, bottoms, shoes, dresses, outerwear, bags, accessories, hats, scarves, jewelry, sunglasses) |
| Splits | nondisjoint/train.json, nondisjoint/valid.json |
| Image format | JPEG, variable resolution |
| Metadata | `polyvore_item_metadata.json` (semantic_category, title, url_name) |
| Embeddings | FashionCLIP 512-dim (pre-computed, see `src/fclip_config.py`) |
| Model trained | `models/model_epoch_15.pth` (TypeAwareNet, 15 epochs) |

### Category Distribution
```
| Category | Count | Percentage |
|---|---|---|
| tops | ~55,000 | 22% |
| bottoms | ~40,000 | 16% |
| shoes | ~35,000 | 14% |
| outerwear | ~25,000 | 10% |
| dresses | ~20,000 | 8% |
| bags | ~22,000 | 9% |
| accessories | ~35,000 | 14% |
| hats/scarves/other | ~18,000 | 7% |
```

### Quality Notes
- Polyvore data is the **gold standard** baseline. Never modify or delete.
- All brand data is **additive** — mixed with Polyvore during training at controlled ratios.
- Polyvore test set is the **regression benchmark**. If fine-tuning degrades Polyvore AUC → reject the model.

---

## 2. Brand Scrapes

### Zara

| Run Date | Items | Images | Outfit Images | Compatibility Pairs | Status |
|---|---|---|---|---|---|
| 2026-04-08 | 5 | 5 | 0 | 0 | ✅ Labeled (Botfather Intercept) |

### H&M

| Run Date | Items | Images | Outfit Images | Compatibility Pairs | Status |
|---|---|---|---|---|---|
| 2026-04-08 | 1 | 1 | 0 | 0 | ✅ Labeled (Mock) |

### Uniqlo

| Run Date | Items | Images | Outfit Images | Compatibility Pairs | Status |
|---|---|---|---|---|---|
| *No runs yet* | — | — | — | — | ⬜ |

---

## 3. Training Data Mixes

| Mix ID | Polyvore Pairs | Brand Pairs | Ratio | Used In Experiment | Result |
|---|---|---|---|---|---|
| *No mixes yet* | — | — | — | — | — |

---

## 4. Quality Gates

Before any scraped data enters training:

- [ ] **Minimum volume**: ≥500 compatibility pairs from brands
- [ ] **Label quality**: VLM confidence mean ≥ 0.8 across batch
- [ ] **Category coverage**: At least 3 of 5 main categories (tops, bottoms, shoes, dresses, outerwear) represented
- [ ] **No duplicates**: Deduplication pass on image hashes (perceptual hash, not MD5)
- [ ] **Manual spot check**: 20 random labeled items manually verified by human

---

## Data Pipeline Status

```
[⬜ SCRAPE] → [⬜ LABEL] → [⬜ VALIDATE] → [⬜ MIX] → [⬜ TRAIN] → [⬜ EVALUATE]
```

**Legend**: ⬜ Not started | 🟡 In progress | ✅ Complete | ❌ Failed
