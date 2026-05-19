# AI Features — Task Backlog

> Updated: 2026-05-19  
> Read `AI_FEATURES.md` before picking up any task — especially the "Phase 0" data pipeline section.  
> Format: `[priority] Task — effort`  
> Priorities: 🔴 High (start now) · 🟡 Medium · 🟢 Low (blocked/later)

---

## 🔴 Phase 0 — Data Pipeline (START HERE)

The model can't be trained without labeled data. This phase has no ML — just Python scripts and a Telegram bot. No GPU needed.

---

### TASK-AI-01 · Reddit Scraper `scripts/scraper/reddit_scraper.py` — 3h

**Goal**: Scrape fashion images from Reddit by style keyword, store metadata in `scraper.db`.

**Subreddits to target**:

| Keyword | Subreddit |
|---|---|
| streetwear | r/streetwear, r/streetwearstarterpacks |
| old money | r/oldmoney, r/preppy |
| dark academia | r/DarkAcademia |
| techwear | r/techwear |
| minimalist | r/minimalist_fashion |
| general | r/malefashionadvice, r/femalefashionadvice, r/WDYWT |

**Implementation**:
```python
# pip install praw requests
import praw, requests, hashlib

reddit = praw.Reddit(
    client_id=os.getenv("REDDIT_CLIENT_ID"),
    client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
    user_agent=os.getenv("REDDIT_USER_AGENT"),
)

def scrape_subreddit(subreddit_name: str, style_label: str, limit: int = 500):
    sub = reddit.subreddit(subreddit_name)
    for post in sub.hot(limit=limit):
        if post.url.endswith((".jpg", ".jpeg", ".png", ".webp")):
            download_and_store(post.url, style_label, source="reddit")
```

**DB schema** (`scraper.db`):
```sql
CREATE TABLE images (
    id          TEXT PRIMARY KEY,   -- sha256 of URL
    url         TEXT UNIQUE,
    local_path  TEXT,
    style_label TEXT,
    source      TEXT,               -- 'reddit' | 'unsplash' | 'pinterest'
    phash       TEXT,
    status      TEXT DEFAULT 'pending',  -- 'pending' | 'approved' | 'rejected'
    reviewed_by TEXT,
    reviewed_at TEXT,
    created_at  TEXT
);
```

**Acceptance criteria**:
- `python scripts/scraper/reddit_scraper.py --keyword streetwear --limit 200` runs without error
- Images saved to `data/raw/{style_label}/`
- DB records created with `status='pending'`
- Already-seen URLs skipped (idempotent re-runs)

---

### TASK-AI-02 · Deduplication `scripts/scraper/dedup.py` — 2h

**Goal**: Block near-duplicate images before they reach Telegram or the dataset.

**Implementation**:
```python
# pip install imagehash Pillow
import imagehash
from PIL import Image

PHASH_THRESHOLD = 5  # Hamming distance — tune if needed

def compute_phash(image_path: str) -> str:
    return str(imagehash.phash(Image.open(image_path)))

def is_duplicate(phash: str, db_conn) -> bool:
    """Check if phash is within threshold of any existing hash."""
    h = imagehash.hex_to_hash(phash)
    existing = db_conn.execute("SELECT phash FROM images WHERE status != 'rejected'").fetchall()
    for row in existing:
        if h - imagehash.hex_to_hash(row[0]) <= PHASH_THRESHOLD:
            return True
    return False
```

**Integration**: Call before inserting any image into DB. If duplicate, skip silently (log to file).

**Acceptance criteria**:
- Running the scraper twice on the same subreddit produces 0 new DB rows
- Reposted images (common on Reddit) do not appear twice in Telegram queue

---

### TASK-AI-03 · Unsplash Scraper `scripts/scraper/unsplash_scraper.py` — 1h

**Goal**: Supplement Reddit with higher-quality images from Unsplash free API.

```python
import requests

BASE = "https://api.unsplash.com"
HEADERS = {"Authorization": f"Client-ID {os.getenv('UNSPLASH_ACCESS_KEY')}"}

def scrape_unsplash(query: str, style_label: str, pages: int = 5):
    for page in range(1, pages + 1):
        resp = requests.get(f"{BASE}/search/photos",
            params={"query": query, "per_page": 30, "page": page},
            headers=HEADERS)
        for photo in resp.json()["results"]:
            url = photo["urls"]["regular"]
            download_and_store(url, style_label, source="unsplash")
```

Free tier: 50 requests/hour. 5 pages × 30 = 150 images per query per hour.

---

### TASK-AI-04 · Telegram Approval Bot `scripts/telegram/bot.py` — 4h

**Goal**: Send pending images to a Telegram chat for human review. Record approve/reject decisions in DB.

**Setup**:
1. Create bot via @BotFather → get `TELEGRAM_BOT_TOKEN`
2. Create a private Telegram group or channel → get `TELEGRAM_APPROVAL_CHAT_ID`
3. Add bot as admin to that group

**Bot behaviour**:
```python
# pip install python-telegram-bot

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CallbackQueryHandler

STYLE_LABELS = ["streetwear", "old_money", "dark_academia", "techwear",
                "clean_girl", "quiet_luxury", "gorpcore", "y2k", "preppy", "minimalist"]

async def send_pending_images(bot, chat_id: int, limit: int = 20):
    """Send up to `limit` pending images from DB to Telegram for review."""
    images = db.get_pending(limit=limit)
    for img in images:
        keyboard = [
            [
                InlineKeyboardButton("✅ Approve", callback_data=f"approve:{img.id}"),
                InlineKeyboardButton("❌ Reject",  callback_data=f"reject:{img.id}"),
            ],
            [InlineKeyboardButton(f"🏷 Relabel ▸", callback_data=f"relabel_menu:{img.id}")]
        ]
        caption = f"Style: *{img.style_label}*\nSource: {img.source}\nID: `{img.id[:8]}`"
        await bot.send_photo(
            chat_id=chat_id,
            photo=img.url,
            caption=caption,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

async def handle_callback(update, context):
    query = update.callback_query
    parts = query.data.split(":")
    action, image_id = parts[0], parts[1]

    if action == "approve":
        db.set_status(image_id, "approved", reviewed_by=str(query.from_user.id))
        await query.answer("✅ Approved")
        await query.edit_message_caption(f"✅ APPROVED — {query.message.caption}")

    elif action == "reject":
        db.set_status(image_id, "rejected", reviewed_by=str(query.from_user.id))
        await query.answer("❌ Rejected")
        await query.delete_message()

    elif action == "relabel_menu":
        # Show style label buttons
        keyboard = [[InlineKeyboardButton(lbl, callback_data=f"relabel:{image_id}:{lbl}")]
                    for lbl in STYLE_LABELS]
        await query.edit_message_reply_markup(InlineKeyboardMarkup(keyboard))

    elif action == "relabel":
        new_label = parts[2]
        db.set_status(image_id, "approved", label=new_label, reviewed_by=str(query.from_user.id))
        await query.answer(f"🏷 Relabeled: {new_label}")
        await query.edit_message_caption(f"✅ APPROVED [{new_label}] — {query.message.caption}")
```

**Run bot**:
```bash
python scripts/telegram/bot.py --send 50    # send 50 pending images
python scripts/telegram/bot.py --listen     # start callback listener
```

**Acceptance criteria**:
- `--send N` pushes N images to Telegram with inline buttons
- Approve → DB status becomes "approved" within 2 seconds
- Reject → DB status becomes "rejected", message deleted from chat
- Relabel → stores new label, original label logged in `relabel_from` column
- Bot is idempotent: already-sent images are not re-sent
- Reviewed count reported: `✅ 150 approved / ❌ 43 rejected / ⏳ 307 pending`

---

### TASK-AI-05 · Dataset Export `scripts/export_dataset.py` — 1h

**Goal**: Export approved images into training-ready directory structure.

```bash
python scripts/export_dataset.py --min-per-class 100 --output dataset/

# Output:
dataset/
├── streetwear/         (e.g., 312 images)
├── old_money/          (e.g., 287 images)
├── dark_academia/      (e.g., 198 images)
└── ...
```

```python
# Also writes dataset/manifest.json:
{
  "exported_at": "2026-05-19T...",
  "total_images": 2847,
  "classes": {
    "streetwear": 312,
    "old_money": 287,
    "dark_academia": 198,
    ...
  }
}
```

**Acceptance criteria**:
- Classes with < `--min-per-class` images are excluded (too few for training)
- No duplicates (enforced by phash) in output
- `manifest.json` written alongside dataset

---

### TASK-AI-06 · Scraper requirements file `scripts/requirements_scraper.txt` — 15min

```
praw>=7.7.0
requests>=2.31.0
imagehash>=4.3.1
Pillow>=10.0.0
python-telegram-bot>=21.0
playwright>=1.40.0
```

Separate from the service `requirements.txt` — scraper runs outside Docker.

---

## 🟡 Phase 1 — Model Training (after ~500 images/class approved)

### TASK-AI-07 · DINOv2 Style Classifier `scripts/train/train_classifier.py` — 1 day

**Goal**: Fine-tune DINOv2-Base on the exported dataset to validate that style classes are learnable.

```python
# torch, torchvision, timm
import torch
import timm
from torchvision import datasets, transforms

model = timm.create_model("vit_base_patch14_dinov2", pretrained=True, num_classes=N_STYLES)

# Training config:
# LR: 1e-4 for head, 1e-5 for backbone
# Epochs: 20, Batch: 32
# Augmentation: RandomHorizontalFlip, ColorJitter, RandomCrop
# Validation: 20% stratified split
```

Target: **top-1 accuracy > 70%** on validation set. If < 50%, data quality problem — check Telegram labels.

**Acceptance criteria**:
- `python scripts/train/train_classifier.py --dataset dataset/ --epochs 20` runs to completion
- Checkpoint saved to `checkpoints/dinov2_style_v1.pth`
- `val_acc` printed per epoch
- Confusion matrix saved to `checkpoints/confusion_matrix_v1.png`

---

### TASK-AI-08 · Hard Negative Mining `scripts/train/mine_hard_negatives.py` — 4h

**Goal**: Find visually similar images from different style classes (the hardest training negatives).

```python
# Strategy:
# 1. Extract DINOv2 embeddings for all images
# 2. Build FAISS index
# 3. For each image in class A, find top-K nearest neighbours in other classes
# 4. Store (anchor, positive, hard_negative) triplets in hard_triplets.csv

import faiss, numpy as np

def mine_hard_negatives(embeddings: dict, labels: dict, k: int = 10):
    """embeddings: {img_id: np.array(768)}, labels: {img_id: style_str}"""
    index = faiss.IndexFlatL2(768)
    ids = list(embeddings.keys())
    vecs = np.stack([embeddings[i] for i in ids]).astype("float32")
    index.add(vecs)
    
    triplets = []
    for i, anchor_id in enumerate(ids):
        anchor_label = labels[anchor_id]
        _, neighbour_idxs = index.search(vecs[i:i+1], k + 1)
        for nidx in neighbour_idxs[0][1:]:  # skip self
            neg_id = ids[nidx]
            if labels[neg_id] != anchor_label:  # different style = hard negative
                triplets.append((anchor_id, neg_id))
                break
    return triplets
```

---

### TASK-AI-09 · Connect trained embeddings to AI service — 3h

**Goal**: Load DINOv2 checkpoint in ai-service and use embeddings for recommendations instead of Jaccard.

- Load checkpoint in `main.py` lifespan
- Add `POST /ai/embed-item` (internal) — encodes an image URL → stores embedding in `SwipeItem.embedding`
- Update `/ai/recommendations` to use cosine similarity on embeddings instead of tag Jaccard

---

## 🟢 Phase 2 — Metric Learning (after Phase 1 accuracy > 70%)

- [ ] **SupCon loss training** — replace classifier head with contrastive loss (SupConLoss)
- [ ] **FAISS index for production** — `GET /ai/similar?item_id=X`
- [ ] **Visual similarity swipe feed** — `GET /swipe/feed?similar_to=ITEM_ID`
- [ ] **Vibe match scoring** — score uploaded outfit against active vibe theme

---

## 🟢 Low Priority / Future

- [ ] **Pinterest scraper** (Playwright) — higher quality than Reddit but harder to build
- [ ] **SerpAPI Google Images** — broader coverage, paid
- [ ] **Clothing type auto-labeling** — zero-shot with CLIP during Telegram review
- [ ] **EVA-CLIP / SigLIP backbone** — upgrade if DINOv2 accuracy plateaus
- [ ] **Outfit compatibility scoring** — top+bottom compatibility (needs taxonomy enforcement)

---

## Technical Debt (existing AI service)

- [ ] Make AI endpoints async (httpx.AsyncClient)
- [ ] Cache style profile (TTL 5min)
- [ ] Pagination for recommendations

---

## Done ✅

- [x] Swipe feed (unseen items, random order)
- [x] Swipe actions (like/dislike/superlike/save)
- [x] Swipe stats endpoint
- [x] Auto-seed 20 items on startup
- [x] Style profile (tag frequency)
- [x] Jaccard tag-similarity recommendations
- [x] Dev seed endpoint (`POST /swipe/seed?count=N`)
- [x] Middleware, logging, health check

---

## Quick Start for AI Team

```bash
# 1. Copy env template
cp .env.example .env
# Fill in: REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_APPROVAL_CHAT_ID

# 2. Install scraper dependencies (separate from service deps)
pip install -r scripts/requirements_scraper.txt

# 3. Scrape Reddit (start with streetwear)
python scripts/scraper/reddit_scraper.py --keyword streetwear --limit 300

# 4. Send to Telegram for review
python scripts/telegram/bot.py --send 50

# 5. Start Telegram callback listener (keep running in background)
python scripts/telegram/bot.py --listen

# 6. Check progress
python scripts/scraper/db.py --stats
# Output: ✅ 150 approved / ❌ 43 rejected / ⏳ 307 pending

# 7. When ready (≥500 approved per class), export
python scripts/export_dataset.py --min-per-class 100 --output dataset/
```
