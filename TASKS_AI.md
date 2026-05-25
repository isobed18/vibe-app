# AI Features - Task Backlog

> Updated: 2026-05-19
> Read `AI_FEATURES.md` before picking up any task.
> Format: `[priority] Task - effort`

---

## Core Goal

Build a vibe-aware fashion model that predicts whether an image or outfit is compatible with a requested style/vibe.

This is not a generic compatibility project. Polyvore and FashionCLIP experiments are treated as prior baselines, not the final direction.

---

## High Priority - Planning and Data Foundation

### TASK-AI-01 - Define Vibe Taxonomy `pipeline/taxonomy/vibes.yaml` - 2h

**Goal**: Create the first controlled vocabulary for Vibe's style labels.

Include:
- `id`
- `display_name`
- `positive_cues`
- `negative_cues`
- `ambiguous_with`
- query templates for scraping

Initial labels:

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

**Acceptance criteria**:
- YAML parses correctly.
- Each vibe has at least 5 positive cues and 5 negative cues.
- Ambiguous labels are documented so reviewers know when to relabel vs mark uncertain.

---

### TASK-AI-02 - Dataset Discovery `pipeline/scraper/dataset_downloader.py` - 4h

**Goal**: Find and document existing style/fashion datasets that can support vibe-aware training.

Candidate datasets:
- Polyvore Outfits: compatibility baseline and regression benchmark.
- Fashionpedia: segmentation and fine-grained attributes.
- DeepFashion / DeepFashion Multimodal: attributes and category grounding.
- Pinterest Fashion Compatibility style datasets if license and access allow.

**Implementation**:
- Create a manifest entry for each dataset.
- Record URL, license, fields, image availability, and whether labels map to Vibe taxonomy.
- Do not download anything with unclear license or broken image availability.

**Acceptance criteria**:
- `docs/ai-stylist/dataset_manifest.md` has a dataset decision table.
- At least 3 candidate datasets are evaluated.
- Each dataset has a recommendation: use, maybe, or reject.

---

### TASK-AI-03 - Scraper DB and Dedup `pipeline/scraper/db.py`, `pipeline/scraper/dedup.py` - 3h

**Goal**: Create the shared storage layer for scraped candidates.

**DB schema**:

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

**Statuses**:
- `pending`
- `sent`
- `approved`
- `rejected`
- `ambiguous`

**Acceptance criteria**:
- Idempotent insert by URL.
- pHash near-duplicate check before Telegram review.
- Stats command prints counts by source, status, and vibe.

---

### TASK-AI-04 - Pinterest Scraper `pipeline/scraper/pinterest_scraper.py` - 1 day

**Goal**: Scrape candidate images by vibe keyword/query from Pinterest-style boards/search pages.

**Notes**:
- Respect rate limits and robots/terms.
- Save source URL and query.
- Expect noise; this source must always pass through Telegram review.

**Acceptance criteria**:
- Can run `python -m pipeline.scraper.pinterest_scraper --vibe old_money --limit 200`.
- Images saved to `data/raw/{vibe}/`.
- DB rows created with `status='pending'`.
- Already-seen URLs and near-duplicates are skipped.

---

### TASK-AI-05 - Google Images / SerpAPI Scraper `pipeline/scraper/google_images_scraper.py` - 4h

**Goal**: Use query templates to collect broad candidate images.

Example query templates:

```text
"old money outfit aesthetic"
"old money street style outfit"
"old money fashion editorial"
"old money outfit men"
"old money outfit women"
```

**Acceptance criteria**:
- Uses `SERPAPI_KEY` or another compliant provider.
- Stores image URL, page URL, query, and proposed vibe.
- Quality filters remove tiny images, logos, obvious product-only thumbnails where not useful.
- No-key generic search fallbacks are probe-only and must not be treated as training data.
- Reads source/query/filter policy from `pipeline/scraper/source_strategy.yaml`.
- Loose queries such as only `old money` are not used for training collection; all training queries include outfit/editorial/lookbook intent.

---

### TASK-AI-06 - Fashion Site / Lookbook Scraper `pipeline/scraper/fashion_site_scraper.py` - 1 day

**Goal**: Collect high-quality outfit/editorial references from allowed fashion sites and brand lookbooks.

**Target use**:
- Better visual quality than broad image search.
- More outfit-level examples.
- Better source provenance.

**Acceptance criteria**:
- Config-driven list of allowed domains.
- Per-domain parser stores source URL, image URL, title/caption when available.
- Every image still goes to Telegram review before training.

---

## High Priority - Human Review

### TASK-AI-07 - Telegram Approval Bot `pipeline/telegram/bot.py` - 1 day

**Goal**: Human-in-the-loop approval before any image enters training.

Reviewer sees:
- Image.
- Proposed vibe.
- Source.
- Query.
- Optional VLM description.

Actions:
- Approve.
- Reject.
- Relabel.
- Ambiguous.
- Edit/add description.

**Acceptance criteria**:
- `--send N` sends pending images.
- Button callbacks update DB within 2 seconds.
- Relabel stores both `proposed_vibe` and `final_vibe`.
- Ambiguous examples are excluded from first training export.
- Reviewed stats are printed.

---

### TASK-AI-08 - Optional VLM Prelabel and Description `pipeline/vlm/prelabel.py` - 1 day

**Goal**: Use a local vision-language model to pre-label and describe images before human review.

Recommended fields:

```json
{
  "description": "monochrome black technical outfit with cargo pockets and layered jacket",
  "suggested_vibes": [{"vibe": "techwear", "confidence": 0.82}],
  "clothing_type": "full_outfit",
  "quality_flags": ["ok"]
}
```

**Acceptance criteria**:
- VLM output is schema-validated.
- Bad JSON is retried or marked for manual-only review.
- Human-edited descriptions are stored as the final training text.
- Default local model follows `pipeline/vlm/model_registry.yaml`.
- Prompt follows `pipeline/vlm/prompts/vibe_description.txt`.
- VLM labels are suggestions only; reviewed `final_vibe` remains source of truth.

---

## Medium Priority - Dataset Export and Training

### TASK-AI-09 - Export Vibe Dataset `pipeline/export_dataset.py` - 4h

**Goal**: Export approved examples into a training-ready multimodal dataset.

Output:

```text
dataset/vibe_v1/
├── images/
├── train.jsonl
├── valid.jsonl
├── test.jsonl
└── manifest.json
```

JSONL row:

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

**Acceptance criteria**:
- Stratified train/valid/test split by vibe.
- Minimum per-vibe threshold enforced.
- Ambiguous rows excluded from v1 training but saved separately.

---

### TASK-AI-10 - Hard Negative Mining `pipeline/train/mine_hard_negatives.py` - 1 day

**Goal**: Build negative pairs/triples where the wrong vibe is plausible.

Strategy:
- Embed all approved images.
- For each image, find nearest neighbors from other vibes.
- Prioritize ambiguous vibe pairs from `vibes.yaml`.
- Ask humans to review mined negatives before using them as strong labels.

**Acceptance criteria**:
- Produces `hard_negatives.jsonl`.
- Includes `anchor_image`, `positive_vibe`, `negative_vibe`, `negative_image`, and distance.
- Samples are reviewable in Telegram.

---

### TASK-AI-11 - Train Vibe-Conditioned Classifier `pipeline/train/train_vibe_classifier.py` - 2 days

**Goal**: Train the first model for:

```text
image + vibe text -> compatible / non-compatible / uncertain
```

Recommended approach:
- V0 without VLM: train `image -> vibe class` from approved scrape labels.
- Build compatible/non-compatible labels from `requested_vibe == reviewed_vibe`.
- Add random cross-vibe negatives first.
- Add reviewed hard negatives later.
- Then upgrade to SigLIP/OpenCLIP/FashionCLIP-like multimodal scoring with optional descriptions.

**Acceptance criteria**:
- Prints per-vibe precision/recall/F1.
- Saves confusion matrix.
- Evaluates hard-negative accuracy.
- Keeps rule-based recommender as production fallback.

---

### TASK-AI-12 - Contrastive Fine-tuning `pipeline/train/train_contrastive.py` - 2 days

**Goal**: Improve retrieval and clustering so vibe-compatible images are near each other semantically and visually.

Losses to evaluate:
- Supervised contrastive loss.
- Binary vibe compatibility loss.
- Optional text-image alignment distillation from VLM descriptions.

**Acceptance criteria**:
- Retrieval top-K by vibe improves over zero-shot baseline.
- Hard negatives separate better than the classifier-only baseline.

---

### TASK-AI-13 - AI Service Integration - 1 day

**Goal**: Add vibe-aware scoring behind the current ai-service.

Endpoints:
- `POST /ai/vibe-score`
- `POST /ai/embed-item` internal
- `GET /ai/recommendations?vibe=old_money`

Rules:
- Keep tag/Jaccard fallback.
- Do not block service startup if model weights are missing.
- Log model version in responses.

---

## Low Priority / Later

- Outfit-level pooling for multi-image posts.
- User-personalized vibe adapters.
- Active learning: send low-confidence production examples to Telegram.
- Larger EVA-CLIP / SigLIP fine-tune if v1 plateaus.
- Segmentation-assisted item decomposition for full outfit photos.

---

## Technical Debt

- Make AI endpoints async.
- Cache style profile.
- Add pagination to recommendations.
- Move large dataset paths and model registry into config.

---

## Done

- Swipe feed.
- Swipe actions.
- Swipe stats endpoint.
- Auto-seed items on startup.
- Style profile from tags.
- Jaccard tag-similarity recommendations.
- Prior FashionCLIP + Polyvore experiment recorded as baseline attempt.

---

## Quick Start for AI Team

```bash
# 1. Create vibe taxonomy
python -m pipeline.taxonomy.validate pipeline/taxonomy/vibes.yaml

# 2. Install pipeline dependencies
pip install -r pipeline/requirements.txt

# 3. Scrape candidates from approved sources
python -m pipeline.scraper.style_image_scraper --vibe old_money --limit 50

# No-key probe only; noisy, useful only to inspect what a source returns
python -m pipeline.scraper.style_image_scraper --vibe old_money --limit 20 --provider bing
python -m pipeline.scraper.export_review_html --vibe old_money

# Local Pinterest keyword path; best current free/local source, still requires review
python -m pipeline.scraper.pinterest_gallerydl_scraper --vibe old_money --limit 50
python -m pipeline.scraper.export_review_html --vibe old_money

# 4. Optional: prelabel with local VLM
python -m pipeline.vlm.prelabel --limit 100

# 5. Send to Telegram review
python -m pipeline.telegram.bot --send 50
python -m pipeline.telegram.bot --listen

# 6. Export reviewed data
python -m pipeline.export_dataset --min-per-vibe 300 --output dataset/vibe_v1/

# 7. Extract Marqo FashionCLIP pairs and train the first vibe head
python -m pipeline.train.extract_embedding_pairs --dataset-dir dataset/vibe_v1 --split train
python -m pipeline.train.train_vibe_head --train-jsonl dataset/vibe_v1/train_pairs.jsonl
```
