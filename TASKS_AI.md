# AI Features — Task Backlog

> Updated: 2026-05-19  
> Read `AI_FEATURES.md` before picking up a task.  
> Format: `[priority] Task — effort`  
> Priorities: 🔴 High · 🟡 Medium · 🟢 Low

---

## 🔴 High Priority

### Recommendation Quality

- [ ] **Recency + action weighting in recommendations** — 2h  
  Current Jaccard scoring treats all likes equally.  
  Add: superlikes weight 3×, likes 1×, saves 0.5×. Likes from last 7 days weight 2× older likes.  
  _File_: `ai_svc/routers/ai.py` → `recommendations()`

- [ ] **Category diversity in recommendation results** — 1h  
  Current: can return 10 pairs of jeans if user liked jeans. Add round-robin across categories.  
  Algorithm: group top candidates by category → interleave before returning top-N.  
  _File_: `ai_svc/routers/ai.py`

- [ ] **Swipe item catalogue expansion** — 2h  
  Current seed: 20 items. Need at least 200 items for meaningful recommendations.  
  Options: scrape a public fashion API (e.g., The Sartorialist RSS, Depop public API) or generate via GPT.  
  Write a script: `scripts/seed_catalogue.py --count 200`  
  _File_: new `scripts/seed_catalogue.py`

### Data

- [ ] **Swipe item image URLs — use real images** — 1h  
  Current: `picsum.photos` (random images, not fashion). Replace with a fashion image dataset or CDN.  
  Minimum viable: use Unsplash fashion collection URLs.

---

## 🟡 Medium Priority

### Collaborative Filtering

- [ ] **Item-item collaborative filtering** — 4h  
  Users who liked item A also liked item B → recommend B to users who liked A but haven't seen B.  
  Implementation: build co-occurrence matrix from `swipe_actions` → find top co-occurring items per item.  
  Library: pure Python dict/Counter, no external ML dependency.  
  _File_: new `ai_svc/core/collaborative.py`

- [ ] **User-item matrix factorization (ALS)** — 6h  
  More powerful collaborative filtering. Build user×item interaction matrix → ALS decomposition.  
  Library: `implicit` (CPU, fast). Install: add `implicit` to `requirements.txt`.  
  Rebuild index nightly or on demand via `POST /ai/rebuild-index`.  
  _File_: new `ai_svc/core/matrix_factorization.py`

### Popularity & Context

- [ ] **Popularity boost from content-service ratings** — 3h  
  High-rated posts in content-service signal trendy styles.  
  `GET /ai/recommendations` → fetch top-rated posts' styles from content-service → boost matching items.  
  _File_: `ai_svc/routers/ai.py` · `ai_svc/core/services.py` (new: `fetch_top_rated_styles()`)

- [ ] **Vibe-aware swipe feed** — 2h  
  If there's an active vibe, boost items matching the vibe's style keywords in the swipe feed.  
  `GET /swipe/feed` → check active vibe from content-service → filter/sort accordingly.  
  _File_: `ai_svc/routers/swipe.py` · add `ai_svc/core/services.py::fetch_active_vibe()`

- [ ] **"Trending now" endpoint** — 2h  
  `GET /ai/trending?limit=10` — items with highest like velocity in last 24h.  
  _File_: `ai_svc/routers/ai.py`

---

## 🟢 Low Priority (Requires GPU / Heavy ML)

> These tasks are blocked on infrastructure decisions. Do not start without a GPU environment or external API budget.

- [ ] **FashionCLIP visual embeddings** — 1-2 days  
  Encode item images using FashionCLIP (512-dim vectors). Store in `SwipeItem.embedding` column (JSON).  
  Reference scripts exist: `scripts/extract_embeddings.py`, `scripts/fclip_train.py`  
  **⚠️ These target the OLD monolith schema — must be adapted for microservices.**  
  Requirements: CUDA GPU or Apple Silicon + ~4GB VRAM. Or use OpenAI CLIP via API.  
  _File_: adapt `scripts/extract_embeddings.py` → `scripts/extract_embeddings_micro.py`

- [ ] **FAISS nearest-neighbor index** — 4h (after embeddings)  
  Build FAISS index from all item embeddings. Serve via `GET /ai/similar?item_id=X`.  
  Reference: `scripts/build_faiss_index.py` — adapt for microservice.  
  Library: `faiss-cpu` (add to requirements.txt).

- [ ] **Visual similarity feed** — 3h (after FAISS)  
  `GET /swipe/feed?similar_to=ITEM_ID` — items visually similar to a given item.  
  Use FAISS index for approximate nearest-neighbor lookup.

- [ ] **Vibe match scoring** — 1 day  
  When user uploads video, score how well it matches vibe prompt.  
  Flow: `POST /posts` → content-service → `POST /ai/score-vibe` → ai-service runs style classifier on thumbnail → returns score → stored in `Post.vibe_match_score`.  
  Current: `Post.vibe_match_score` column exists but is always `null`.

- [ ] **Outfit generation (stretch)** — separate project  
  Given user's style profile → generate outfit recommendations using diffusion model or GPT-4V.

---

## Technical Debt

- [ ] **Make AI endpoints async** — 2h  
  All AI endpoints currently use sync `httpx`. Switch to `httpx.AsyncClient` + `async def` routes.  
  Requires: `asyncio` event loop in each endpoint. Uvicorn already supports this.

- [ ] **Cache style profile** — 1h  
  Style profile computed on every request from raw DB queries. Cache in memory (TTL 5min) or Redis.

- [ ] **Pagination for recommendations** — 30min  
  `GET /ai/recommendations` currently returns all results. Add `page` + `limit`.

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
