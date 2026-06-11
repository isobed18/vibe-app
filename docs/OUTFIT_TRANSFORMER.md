# Outfit Transformer — capabilities & what we implemented

Reference: Sarkar et al., *"Outfit Transformer: Learning Outfit Representations
for Fashion Recommendation"* (CVPR 2022, arXiv:2204.04812). Our checkpoints are
the CLIP-backbone variant trained on **Polyvore** — so on Polyvore items there is
**zero domain gap**.

## What the model can do (from the paper)

The model learns an **outfit-level** representation with the self-attention
transformer over item embeddings, using two task-specific tokens:

1. **Compatibility Prediction (CP)** — an **outfit token** aggregates the whole
   set into one embedding; a classifier head outputs a compatibility score in
   `[0,1]`. *"Do these items go well together?"*

2. **Fill-in-the-Blank (FITB)** — given a partial outfit and a small set of
   candidate items for one blank slot, pick the most compatible candidate. (A
   special, small-candidate case of retrieval.)

3. **Complementary Item Retrieval (CIR)** — a **target-item token** takes the
   partial outfit **plus a target specification** (a category *or a free-text
   description*) and produces a single **target item embedding**. Items in a
   large catalog are pre-embedded once; retrieval is **KNN (cosine) search**
   against that index. *"Find the top that best completes this outfit."* This is
   the headline, large-scale capability and is why catalog **descriptions
   matter** (they sharpen the target token).

Training niceties from the paper we rely on implicitly via the checkpoint:
set-wise outfit ranking loss for CIR, CP pre-training, curriculum learning, and
the CLIP backbone (our `*_clip_best.pth`) which gives the SOTA numbers.

## What we implemented (in this repo)

`services/ai-service/ai_svc/core/outfit_transformer_engine.py` wraps the repo
model and exposes:

| Capability | Engine method | Endpoint | Status |
|---|---|---|---|
| CP score for a set | `score_outfit` | (used internally) | ✅ real model |
| CP-ranked outfits from your **own** wardrobe | `recommend_combinations` | `GET /ai/wardrobe/recommend` | ✅ verified |
| CIR over your **own** items (brute-force cosine) | `complete_outfit` | `GET /ai/wardrobe/recommend/complete` | ✅ |
| Item embedding (for indexing) | `embed_items` | — | ✅ |
| CIR over the **full Polyvore catalog** (KNN) | `complete_from_polyvore` | `GET /ai/wardrobe/recommend/polyvore` | ✅ gender-filtered, needs prebuilt index |
| FITB (pick best of a candidate set) | via `complete_outfit` ranking | — | ✅ implicit |

- The Polyvore index is built by `scripts/polyvore_ingest.py` (per-gender
  `embeddings.npy` + `manifest.json`); `complete_from_polyvore` loads it and does
  cosine KNN of the CIR target embedding against the catalog, **gender-filtered**.
- Every recommendation carries a **compatibility/similarity score**.

## The three product modes (what you asked for)

1. **Pick a few items → best missing item** — `complete_outfit` (own items) or
   `complete_from_polyvore` (whole catalog), both via the CIR target embedding.
2. **Recommend only within the user's own wardrobe** — `recommend_combinations`
   (assemble + CP-rank) and `complete_outfit`.
3. **Compatibility score everywhere** — returned on every result.

## Scale / vector DB
- Current Polyvore index: **male 1806** (the dataset's entire male set with
  images) + **female 5000**, built by `scripts/polyvore_ingest.py --per-gender`.
- CIR retrieval is a brute-force cosine (`emb @ q`) over the gender-filtered,
  slot-filtered subset (a few thousand 128-dim vectors) — **instant**, so a
  vector DB (FAISS) isn't needed at this scale. Wire FAISS only if the catalog
  grows past ~50–100k vectors per query.

## Notes
- VTO default model is **fashn** (`VTON_MODEL` in `.env`); switch with
  `scripts/switch_vton.py`.
- Models run in the GPU helper (`scripts/ml_backend.py`), loaded lazily and kept
  resident in VRAM (that's the GPU memory you saw — expected, not a leak).
- User photos of their own clothes are background-removed with
  `mattmdjaga/segformer_b2_clothes` before embedding, so wardrobe items match the
  clean, isolated-garment style the model was trained on.
- Runtime setup and backend verification live in [`docs/WARDROBE_AI_RUNTIME.md`](WARDROBE_AI_RUNTIME.md). Recommendation responses include `model_backend`; it must be `outfit_transformer` for the real Polyvore-trained path. `ranking_v2` is only the app scoring wrapper, not proof that the OT checkpoint was used.
