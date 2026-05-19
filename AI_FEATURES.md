# Vibe App — AI Features Guide

> AI service deep-dive. Read `PROJECT_OVERVIEW.md` first.

---

## Current State

The AI service (`ai-service :8004`) currently implements a **rule-based recommendation system** — no ML models, no embeddings, no GPU required. It works but produces basic recommendations.

### What exists

| Feature | Status | Quality |
|---|---|---|
| Swipe feed (unseen items) | ✅ Done | Good — filters already-swiped |
| Swipe actions (like/dislike/superlike/save) | ✅ Done | Good |
| Swipe stats | ✅ Done | Good |
| Swipe item seed (startup) | ✅ Done | 20 items auto-seeded |
| Style profile | ✅ Done | Basic — tag frequency counts |
| Recommendations | ✅ Done | Basic — Jaccard tag similarity |

### Current recommendation algorithm

```python
# In ai_svc/routers/ai.py → /ai/recommendations
1. Collect all item_ids the user liked/superliked/saved
2. Extract style_tags from liked items → liked_tags (set)
3. For each unseen item, score = |liked_tags ∩ item_tags| / |liked_tags ∪ item_tags|
4. Return top-N by score
```

This is Jaccard similarity on text tags. It works but ignores:
- Visual similarity (image content)
- Temporal trends (what's popular now)
- Collaborative filtering (what similar users like)
- Post performance (avg_rating, vibe_match_score)

---

## SwipeItem Model

```python
class SwipeItem(Base):
    id           = Column(String, PK)
    name         = Column(String)
    image_url    = Column(String)
    category     = Column(String)      # outerwear, tops, bottoms, shoes, dresses, accessories
    subcategory  = Column(String, nullable=True)
    brand        = Column(String, nullable=True)
    style_tags   = Column(Text)        # JSON array: ["minimalist", "smart-casual"]
    colors       = Column(Text)        # JSON array: ["black", "white"]
    pattern      = Column(String, nullable=True)
    season       = Column(String, nullable=True)
    formality    = Column(String, nullable=True)
    price        = Column(Float, nullable=True)
    source       = Column(String)      # "seed" | "scraped" | "user"
    embedding    = Column(Text, nullable=True)  # reserved for future vector storage
```

The `embedding` column exists but is not used yet. It's reserved for FashionCLIP or similar.

---

## SwipeAction Model

```python
class SwipeAction(Base):
    id         = Column(String, PK)
    user_id    = Column(String)         # cross-service ref to user-service
    item_id    = Column(String, FK→swipe_items)
    action     = Column(Enum("like","dislike","superlike","save"))
    created_at = Column(DateTime)
    UniqueConstraint(user_id, item_id)  # can't swipe same item twice
```

---

## API Endpoints

```
GET  /swipe/feed?limit=20&category=tops
     → {items: [...SwipeItemOut], remaining: int}
     Excludes already-swiped items for current user.

POST /swipe/
     Body: {item_id: str, action: "like"|"dislike"|"superlike"|"save"}
     → SwipeActionOut
     409 if already swiped.

GET  /swipe/stats
     → {total_swipes, likes, dislikes, superlikes, saves}

GET  /ai/style-profile
     → {style_tags: [...top10], top_categories: [...top5], favorite_brands: [...top5], total_likes: int}

GET  /ai/recommendations?limit=10
     → [{id, name, image_url, category, score}, ...]
     Score = Jaccard similarity with liked items' tags.
     Returns random if no swipe history.
```

---

## Planned Improvements (see `TASKS_AI.md`)

### Level 1 — Better rules (no ML)

- **Recency weighting**: recent swipes count more than old ones
- **Action weighting**: superlike > like > save (different signals)
- **Category diversity**: don't recommend 10 pairs of jeans in a row
- **Popularity boost**: items with high avg_rating in content-service rank higher

### Level 2 — Collaborative filtering (no GPU)

- **Item-item similarity**: users who liked A also liked B
- **Matrix factorization**: ALS or SVD on the user×item interaction matrix (scipy/implicit)
- Can run on CPU, ~100ms per recommendation batch

### Level 3 — Vision-based (GPU recommended)

- **FashionCLIP embeddings**: encode item images → 512-dim vectors
- **FAISS index**: approximate nearest-neighbor search in embedding space
- **Visual similarity feed**: "more like this" recommendations
- Scripts exist in `/scripts/` from old WardrobeAware project:
  - `scripts/build_faiss_index.py` — builds FAISS index from embeddings
  - `scripts/extract_embeddings.py` — extracts FashionCLIP embeddings
  - `scripts/fclip_train.py` — fine-tunes FashionCLIP on fashion categories
  - **These scripts target the OLD monolith schema — must be adapted for microservices**

### Level 4 — Vibe match scoring

- When a user posts a video, score how well it matches the vibe prompt
- `POST /posts` → content-service calls ai-service `/ai/score-vibe?vibe_id=X&post_id=Y`
- ai-service fetches the video thumbnail → runs through style classifier → returns score
- Score stored in `Post.vibe_match_score`

---

## Seeded Items

On startup, 20 fashion items are auto-seeded if the DB is empty:

```
Oversized Blazer, Slim Fit Jeans, Cropped Hoodie, Leather Ankle Boots,
Wide Leg Trousers, Floral Midi Dress, Denim Jacket, White Sneakers,
Ribbed Turtleneck, Pleated Mini Skirt, Trench Coat, Chunky Loafers,
Cargo Pants, Satin Slip Dress, Knit Cardigan, Platform Boots,
Linen Wide-Leg Pants, Bucket Hat, Oversized Graphic Tee, Tailored Blazer
```

To add more items use the dev endpoint (no auth required):
```
POST /swipe/seed?count=50
```

---

## Inter-service Integration (current gaps)

| Gap | Description | Priority |
|---|---|---|
| Post ratings → swipe weights | High-rated posts from content-service should influence swipe recommendations | Medium |
| User rank_tier → item suggestions | Gold-tier users might prefer premium brands | Low |
| Vibe theme → swipe filter | If active vibe is "Streetwear Week", boost streetwear items | Medium |

---

## File Reference

```
services/ai-service/
├── main.py                    lifespan seed, middleware, health
├── ai_svc/
│   ├── config.py
│   ├── database.py            WAL mode
│   ├── core/
│   │   ├── auth.py            JWT validation
│   │   └── middleware.py      logging, error handler
│   ├── models/
│   │   └── swipe.py           SwipeItem, SwipeAction
│   ├── routers/
│   │   ├── swipe.py           feed, action, stats, seed
│   │   └── ai.py              style-profile, recommendations
│   └── schemas/
│       └── swipe.py           SwipeItemOut, SwipeFeedOut, SwipeStatsOut, etc.
```
