"""
Self-test for the Outfit Transformer engine — RUN THIS ON THE GPU/MODEL MACHINE
(the same env that runs scripts/ml_backend.py, with torch + CLIP + the
outfit-transformer deps installed and the checkpoints present in
outfit-transformer/).

It exercises the three operations end-to-end with either real images (pass a
directory of images) or generated placeholder images.

Usage:
    python -m scripts.test_outfit_transformer
    python -m scripts.test_outfit_transformer --images path/to/dir   # uses real imgs
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in [str(PROJECT_ROOT), str(PROJECT_ROOT / "services/ai-service"), str(PROJECT_ROOT / "outfit-transformer")]:
    if p not in sys.path:
        sys.path.insert(0, p)

from PIL import Image
from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine


def _placeholder(color):
    return Image.new("RGB", (224, 224), color)


def build_items(images_dir: str | None):
    cats = ["tops", "bottoms", "shoes", "outerwear", "bags", "accessories"]
    colors = [(200, 60, 60), (40, 40, 120), (30, 30, 30), (90, 70, 50), (160, 120, 40), (120, 120, 120)]
    items = []
    img_files = []
    if images_dir:
        img_files = sorted([p for p in Path(images_dir).glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"}])
    for i, cat in enumerate(cats):
        img = Image.open(img_files[i]).convert("RGB") if i < len(img_files) else _placeholder(colors[i])
        items.append({"id": f"item_{i}", "category": cat, "image": img, "description": cat})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", default=None, help="optional dir of real item images")
    args = ap.parse_args()

    eng = OutfitTransformerEngine()
    items = build_items(args.images)
    print(f"Loaded {len(items)} test items. Device will be: cuda if available else cpu.")

    # 1) compatibility score for a full outfit
    score = eng.score_outfit(items[:4])
    print(f"[score_outfit] compatibility(top,bottom,shoes,outerwear) = {score:.4f}")

    # 2) best combinations from the 'wardrobe'
    recs = eng.recommend_combinations(items, top_k=3)
    print("[recommend_combinations] top outfits:")
    for r in recs:
        print("   ", r)

    # 3) complete a partial outfit (seed = top+bottom; candidates = the rest)
    seed = [it for it in items if it["category"] in ("tops", "bottoms")]
    cands = [it for it in items if it["category"] not in ("tops", "bottoms")]
    comp = eng.complete_outfit(seed, cands, target_category="shoes", top_k=3)
    print("[complete_outfit] best complements for top+bottom:")
    for c in comp:
        print("   ", c)

    print("\nOK — Outfit Transformer engine ran all three operations.")


if __name__ == "__main__":
    main()
