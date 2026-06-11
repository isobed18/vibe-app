# Wardrobe AI Runtime

This file documents the runtime split for wardrobe AI. It is intentionally about
the app runtime, not model training.

## Recommendation Source Of Truth

Wardrobe recommendations are expected to use the external Outfit Transformer
repository and its Polyvore-trained checkpoints.

The production recommendation path is:

```text
mobile app
-> ai-service /ai/wardrobe/*
-> WARDROBE_HELPER_URL, default http://host.docker.internal:8010
-> scripts/ml_backend.py
-> OutfitTransformerEngine
-> outfit-transformer checkpoints and Polyvore index
```

Important endpoints:

```text
GET  /ai/wardrobe/recommend           own wardrobe outfit assembly, OT CP score
GET  /ai/wardrobe/recommend/complete  own wardrobe complementary item, OT CIR
GET  /ai/wardrobe/recommend/polyvore  Polyvore catalog completion, OT CIR + KNN
GET  /ai/wardrobe/fill-slot           own wardrobe FITB or Polyvore CIR
POST /ai/wardrobe/score               whole outfit compatibility, OT CP score
```

Responses expose two backend fields:

```text
backend        ranking layer or fallback wrapper, usually ranking_v2
model_backend  actual model backend: outfit_transformer, lightweight, or tag_heuristic_fallback
```

If `model_backend` is not `outfit_transformer`, the request did not use the real
Polyvore-trained Outfit Transformer path.

## VLM Scope

The post/vibe-check creation flow does not call VLM from the frontend.

The VLM is only used during wardrobe item processing to create metadata such as
item name, style tags, materials, pattern, and notes. The category decision is
owned by the FashionCLIP zero-shot category classifier when available.

Recommendation scoring should not depend on a live VLM call. If the model helper
or item images are unavailable, the service may use `tag_heuristic_fallback`,
which uses stored labels and style tags. That fallback is not the real recommender.

## Required Runtime Pieces

Set these in your private `.env` or terminal, not in committed code:

```powershell
$env:OUTFIT_TRANSFORMER_DIR = "C:\path\to\outfit-transformer"
$env:POLYVORE_DIR = "C:\path\to\data\polyvore_outfits"
$env:POLYVORE_OT_INDEX = "C:\path\to\data\polyvore_outfits\precomputed_ot"
$env:WARDROBE_HELPER_URL = "http://host.docker.internal:8010"
$env:VLM_MODEL = "qwen2.5vl:7b"
```

`OUTFIT_TRANSFORMER_DIR` must contain the external repo and at least one real
checkpoint:

```text
compatibility_clip_best.pth or compatibillity_clip_best.pth
complementary_clip_best.pth or complementary_clip_best.pt
```

`POLYVORE_OT_INDEX` must contain:

```text
polyvore_male_embeddings.npy
polyvore_male_manifest.json
polyvore_female_embeddings.npy
polyvore_female_manifest.json
```

If those files were built with the lightweight fallback, Polyvore recommendations
will also be lightweight. Rebuild the index with the real Outfit Transformer
helper active.

## Startup Commands

These commands are intentionally listed here but not run by agents unless asked.

```powershell
docker compose up -d --build
```

```powershell
python scripts/ml_backend.py --host 0.0.0.0 --port 8010
```

For the app's compact local Polyvore swipe catalog, build the runtime KNN index
from the checked-in catalog images:

```powershell
$env:OUTFIT_TRANSFORMER_DIR = "C:\Users\ishak\WardrobeAware\outfit-transformer"
python scripts\build_polyvore_swipe_index.py --backend outfit_transformer --batch 32
```

This writes to the helper's default Polyvore index path:

```text
data/polyvore_outfits/precomputed_ot
```

After startup, check:

```powershell
curl http://localhost:8010/health
```

Then use any wardrobe recommendation endpoint and verify:

```text
model_backend == outfit_transformer
```
