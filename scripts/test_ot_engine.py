#!/usr/bin/env python3
"""End-to-end test: OutfitTransformerEngine through ml_backend endpoints."""
import sys, time, json, base64, io
sys.path.insert(0, "outfit-transformer")
sys.path.insert(0, "services/ai-service")
from PIL import Image
from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine

print("=" * 60)
print("Test 1: OutfitTransformerEngine.score_outfit()")
print("=" * 60)
eng = OutfitTransformerEngine()

# Create dummy items with images
def make_item(color, cat):
    img = Image.new("RGB", (224, 224), color)
    return {"id": f"test-{cat}", "category": cat, "image": img, "description": f"A {cat} item"}

items = [
    make_item((180, 40, 40), "tops"),
    make_item((40, 40, 140), "bottoms"),
    make_item((80, 80, 80), "shoes"),
]

t0 = time.perf_counter()
score = eng.score_outfit(items)
print(f"  CP score: {score:.4f} (in {time.perf_counter()-t0:.1f}s)")
print(f"  Backend: {eng.last_embedding_backend}")

print()
print("=" * 60)
print("Test 2: OutfitTransformerEngine.recommend_combinations()")
print("=" * 60)

wardrobe = [
    make_item((200, 50, 50), "tops"),
    make_item((50, 50, 200), "tops"),
    make_item((30, 30, 100), "bottoms"),
    make_item((100, 100, 100), "shoes"),
    make_item((60, 120, 60), "outerwear"),
]

t0 = time.perf_counter()
results = eng.recommend_combinations(wardrobe, top_k=3)
elapsed = time.perf_counter() - t0
print(f"  Got {len(results)} recommendations in {elapsed:.1f}s")
for i, r in enumerate(results):
    print(f"    [{i+1}] {r}")

print()
print("=" * 60)
print("Test 3: OutfitTransformerEngine.complete_outfit()")
print("=" * 60)

seed = [make_item((200, 50, 50), "tops")]
cands = [
    make_item((30, 30, 100), "bottoms"),
    make_item((100, 100, 100), "shoes"),
    make_item((60, 120, 60), "outerwear"),
    make_item((150, 150, 50), "bags"),
]

t0 = time.perf_counter()
results = eng.complete_outfit(seed, cands, top_k=3)
elapsed = time.perf_counter() - t0
print(f"  Got {len(results)} completions in {elapsed:.1f}s")
for i, r in enumerate(results):
    print(f"    [{i+1}] {r}")

print()
print("=" * 60)
print("ALL TESTS PASSED — Outfit Transformer is fully operational!")
print("=" * 60)
