# Vibe App — AI Features Guide

> AI service deep-dive. Read `PROJECT_OVERVIEW.md` first, then `TASKS_AI.md` for the work queue.

---

## Strategic Direction

We are building a **style-aware fashion embedding model** — not a generic recommender.

**Goal**: A model that understands *aesthetic style* (not just item categories or brand logos):
- "This outfit is *old money*"
- "This item belongs in *dark academia* space"
- "These two pieces are *streetwear*-compatible"

**Approach chosen**: **Pure style-based learning** — scrape images by style keyword, label via Telegram human-in-the-loop, train style embeddings.

**Why not luxury brand imitation**: Brand outfits are cleaner supervision but too narrow. Style keywords generalise better and cover real user behaviour.

---

## Phase 0 — Data Pipeline (AI Team's First Priority)

Before any model training, we need a labeled image dataset. The pipeline is:

```
[Scraper] → [Dedup] → [Telegram approval bot] → [Labeled dataset] → [Model training]
```

### Step 1 — Scraping

**Style keywords to scrape** (start with these, expand later):

| Tier | Keywords |
|---|---|
| Core | streetwear, old money, dark academia, techwear, clean girl |
| Expansion | quiet luxury, gorpcore, y2k, preppy, cottagecore |
| Aesthetic | bohemian, minimalist, maximalist, coastal grandmother, mob wife |

**Sources** (in order of implementation ease):

| Source | Method | Notes |
|---|---|---|
| Reddit fashion subreddits | Reddit API (free, PRAW) | r/malefashionadvice, r/femalefashionadvice, r/streetwear, r/oldmoney, r/DarkAcademia |
| Pinterest | Playwright browser automation | Requires handling infinite scroll + login wall |
| Google Images | SerpAPI or Playwright | SerpAPI is paid but reliable |
| Unsplash | Free API | `GET /search/photos?query=streetwear` — good quality, CC0 license |

**Target**: 500–1000 images per style keyword, 10 keywords = ~7,000 images minimum.

### Step 2 — Deduplication

Perceptual hashing prevents storing near-duplicate images (same photo, different crop/compression).

```python
# Library: imagehash (pip install imagehash Pillow)
import imagehash
from PIL import Image

def is_duplicate(img_path: str, seen_hashes: set, threshold: int = 5) -> bool:
    """Return True if image is too similar to one already seen."""
    h = imagehash.phash(Image.open(img_path))
    for seen in seen_hashes:
        if h - seen <= threshold:   # Hamming distance ≤ 5 = near-duplicate
            return True
    seen_hashes.add(h)
    return False
```

Store hashes in `scraper.db` — SQLite table `image_hashes(url TEXT, phash TEXT, style_keyword TEXT, status TEXT)`.

### Step 3 — Telegram Approval Bot

**Purpose**: Human review before images enter the training dataset.  
An image that looks like "streetwear" on Google Images may actually be a meme, low quality, or mislabeled.

**Workflow**:

```
Scraper stores image → Bot sends to Telegram channel
                                ↓
            Reviewer sees: image + scraped style keyword
                                ↓
              [✅ Approve] [❌ Reject] [🏷 Relabel ▸ ...]
                                ↓
         Approved → status="approved" in DB
         Rejected → status="rejected" (never used for training)
         Relabeled → status="approved", label=new_label
```

**Telegram bot setup** (python-telegram-bot library):

```python
# Bot receives inline keyboard callbacks:
# callback_data: "approve:{image_id}" | "reject:{image_id}" | "relabel:{image_id}:{new_label}"

async def handle_callback(update, context):
    query = update.callback_query
    parts = query.data.split(":")
    action = parts[0]
    image_id = parts[1]

    if action == "approve":
        db.update_status(image_id, "approved")
    elif action == "reject":
        db.update_status(image_id, "rejected")
    elif action == "relabel":
        db.update_status(image_id, "approved", label=parts[2])

    await query.answer("✅ Logged")
```

**Telegram environment variables** (add to `.env`):

```
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_APPROVAL_CHAT_ID=your_channel_or_group_id
```

**Throughput**: One reviewer can process ~200 images/hour with inline buttons. Target: 500 approved images per style label before starting training.

### Step 4 — Dataset Export

Once enough images are approved, export training dataset:

```python
# scripts/export_dataset.py
# Output structure:
dataset/
├── streetwear/
│   ├── img_001.jpg
│   ├── img_002.jpg
│   └── ...
├── old_money/
│   └── ...
└── dark_academia/
    └── ...
```

Each directory = one style class. This format works directly with `ImageFolder` in PyTorch/torchvision.

---

## Phase 1 — Model Training

### Backbone choice

Based on our Reddit post discussion, **do not use FashionCLIP** for style understanding:
- FashionCLIP learns semantic similarity (item type, color), not aesthetic style
- It confuses "black blazer = old money" with "black blazer = streetwear"

**Recommended backbone**: **DINOv2-Base** (ViT-B/14)

| Model | Params | Why |
|---|---|---|
| DINOv2-Base | 86M | Self-supervised, strong visual features, no text bias |
| SigLIP | 400M+ | Good but overkill for Phase 1 |
| EVA-CLIP | 1B+ | GPU-heavy, save for Phase 3 |
| FashionCLIP | 149M | ❌ Too semantic, not aesthetic |

### Training approach — Supervised style classification first

Phase 1 = simple classifier to validate that the data pipeline works.

```python
# Supervised: DINOv2 backbone + linear head → N style classes
# Loss: CrossEntropyLoss
# Batch: 32, LR: 1e-4, Epochs: 20
# Target metric: top-1 accuracy > 70% on held-out validation set
```

### Phase 2 — Metric learning

Once the classifier works, switch to **contrastive learning** for embeddings:

**Loss**: SupConLoss (Supervised Contrastive Loss)
- Positive pairs = same style keyword
- Hard negatives = visually similar items from different styles (e.g. two black jackets, different aesthetics)

**Hard negative strategy** (from Reddit discussion):
1. Train Phase 1 classifier first
2. Find items where classifier is confused (low confidence, wrong prediction) → these are natural hard negatives
3. Mine cross-style pairs with high visual similarity (small L2 distance in DINOv2 embedding space) but different style labels

```python
# Hard negative mining: for each anchor in style A,
# find the item in style B with SMALLEST DINOv2 embedding distance
# These are "visually similar but stylistically different" — ideal hard negatives
```

### Clothing taxonomy

Required for triplet construction (don't compare top vs pants as negatives — they're incompatible by structure, not style):

```
Level 1 (required):
  outerwear | tops | bottoms | dresses | footwear | accessories

Level 2 (optional later):
  tops → shirt | tee | hoodie | blouse | knit
  bottoms → jeans | trousers | shorts | skirt
  outerwear → jacket | coat | blazer
```

Add `clothing_type` column to `ImageMetadata` DB table. Auto-label with a zero-shot classifier (DINOv2 + CLIP) or manually during Telegram approval step.

---

## Current AI Service State

The `ai-service` (`:8004`) currently runs a **rule-based recommender** — no ML, no GPU.  
It works and is production-ready as a placeholder.

### What exists

| Feature | Status | Notes |
|---|---|---|
| Swipe feed | ✅ Done | Filters already-swiped items |
| Swipe actions (like/dislike/superlike/save) | ✅ Done | |
| Swipe stats | ✅ Done | |
| 20 seed items on startup | ✅ Done | |
| Style profile | ✅ Done | Tag frequency counts |
| Recommendations | ✅ Done | Jaccard tag similarity — basic but works |

### Current recommendation algorithm

```python
# ai_svc/routers/ai.py → /ai/recommendations
# 1. Liked item IDs → extract style_tags → liked_tags set
# 2. For unseen items: score = Jaccard(liked_tags, item_tags)
# 3. Return top-N by score
```

This **stays in production** until Phase 1 model is ready to replace it.

---

## SwipeItem DB Model

```python
class SwipeItem(Base):
    id           = Column(String, PK)
    name         = Column(String)
    image_url    = Column(String)
    category     = Column(String)      # outerwear/tops/bottoms/shoes/dresses/accessories
    subcategory  = Column(String, nullable=True)
    brand        = Column(String, nullable=True)
    style_tags   = Column(Text)        # JSON array: ["streetwear", "techwear"]
    colors       = Column(Text)        # JSON array: ["black", "grey"]
    pattern      = Column(String, nullable=True)
    season       = Column(String, nullable=True)
    formality    = Column(String, nullable=True)
    price        = Column(Float, nullable=True)
    source       = Column(String)      # "seed" | "scraped" | "user"
    embedding    = Column(Text, nullable=True)  # reserved: DINOv2 vector (JSON)
```

---

## API Endpoints (current)

```
GET  /swipe/feed?limit=20&category=tops
POST /swipe/
     Body: {item_id, action: "like"|"dislike"|"superlike"|"save"}
GET  /swipe/stats
GET  /ai/style-profile
GET  /ai/recommendations?limit=10
POST /swipe/seed?count=N    # dev only, no auth
```

---

## Infrastructure Requirements

| Phase | GPU | RAM | Storage |
|---|---|---|---|
| Phase 0 (scraping + Telegram) | None | 2GB | ~10GB for images |
| Phase 1 (DINOv2 classifier) | Recommended (8GB VRAM) | 16GB | +5GB checkpoints |
| Phase 2 (metric learning) | Required (16GB VRAM) | 32GB | +10GB |

**Minimum for Phase 0**: Any laptop. Scraping + Telegram bot runs on CPU.

---

## File Reference — Current AI Service

```
services/ai-service/
├── main.py
├── ai_svc/
│   ├── config.py
│   ├── database.py            WAL mode SQLite
│   ├── core/
│   │   ├── auth.py
│   │   └── middleware.py
│   ├── models/
│   │   └── swipe.py           SwipeItem, SwipeAction
│   ├── routers/
│   │   ├── swipe.py
│   │   └── ai.py
│   └── schemas/
│       └── swipe.py
```

## File Reference — Scraping Pipeline (to be created)

```
scripts/
├── scraper/
│   ├── __init__.py
│   ├── reddit_scraper.py      PRAW-based Reddit image scraper
│   ├── unsplash_scraper.py    Unsplash API scraper
│   ├── pinterest_scraper.py   Playwright-based Pinterest scraper
│   ├── dedup.py               pHash deduplication
│   └── db.py                  scraper.db SQLite operations
├── telegram/
│   ├── __init__.py
│   ├── bot.py                 Telegram approval bot
│   └── keyboards.py           Inline keyboard builder
├── export_dataset.py          Export approved images to dataset/
└── requirements_scraper.txt   praw, imagehash, Pillow, playwright, python-telegram-bot
```

---

## Environment Variables (new — add to .env)

```bash
# Telegram approval bot
TELEGRAM_BOT_TOKEN=
TELEGRAM_APPROVAL_CHAT_ID=

# Reddit API (free — register at reddit.com/prefs/apps)
REDDIT_CLIENT_ID=
REDDIT_CLIENT_SECRET=
REDDIT_USER_AGENT=vibe-scraper/1.0

# Unsplash API (free tier: 50 req/hour)
UNSPLASH_ACCESS_KEY=

# SerpAPI (optional, paid — for Google Images)
SERPAPI_KEY=
```
