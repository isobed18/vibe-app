"""
Polyvore ingest — build a gender-split, Outfit-Transformer item index from the
Polyvore dataset so the recommender can suggest real catalog items that
complement a user's outfit.

RUN THIS ON THE GPU/MODEL MACHINE (same env as scripts/ml_backend.py — torch +
the outfit-transformer deps + checkpoints present). The Polyvore extraction at
D:\projects\polyvore_outfits must be complete.

What it does
------------
1. categories.csv → {category_id: (sub_category, main_category, gender)} where
   gender = "male" if sub_category starts with "male", else "female"
   (per the dataset's convention).
2. polyvore_item_metadata.json → {item_id: {category_id, ...}}.
3. For each item with an image, resolve gender + normalized slot, embed the
   image with the Outfit Transformer (embed_item), and collect rows.
4. Save, per gender:
     <out>/polyvore_<gender>_embeddings.npy   (N, D) float32, L2-normalized
     <out>/polyvore_<gender>_manifest.json    [{item_id, gender, category, slot, image}]
   These power gender-filtered complementary-item retrieval (brute-force or
   FAISS) in the recommender.

Usage:
    python -m scripts.polyvore_ingest \
        --polyvore-dir "D:/projects/polyvore_outfits" \
        --out "D:/projects/polyvore_outfits/precomputed_ot" \
        --limit 0            # 0 = all items; set small for a smoke test
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in [str(PROJECT_ROOT), str(PROJECT_ROOT / "services/ai-service"), str(PROJECT_ROOT / "outfit-transformer")]:
    if p not in sys.path:
        sys.path.insert(0, p)


def load_categories(polyvore_dir: Path) -> dict:
    """category_id -> {'sub': str, 'main': str, 'gender': 'male'|'female'}."""
    out = {}
    with open(polyvore_dir / "categories.csv", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if len(row) < 3 or row[0].strip().lower() == "category_id":
                continue
            cid, sub, main = row[0].strip(), row[1].strip(), row[2].strip()
            gender = "male" if sub.lower().startswith("male") else "female"
            out[cid] = {"sub": sub, "main": main.lower(), "gender": gender}
    return out


def load_metadata(polyvore_dir: Path) -> dict:
    with open(polyvore_dir / "polyvore_item_metadata.json", encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--polyvore-dir", default="D:/projects/polyvore_outfits")
    ap.add_argument("--out", default=None, help="output dir (default: <polyvore>/precomputed_ot)")
    ap.add_argument("--per-gender", type=int, default=2000, help="max items per gender (0 = all)")
    ap.add_argument("--batch", type=int, default=64)
    args = ap.parse_args()

    import numpy as np
    from PIL import Image
    from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine, normalize_category

    polyvore_dir = Path(args.polyvore_dir)
    out_dir = Path(args.out) if args.out else (polyvore_dir / "precomputed_ot")
    out_dir.mkdir(parents=True, exist_ok=True)
    images_dir = polyvore_dir / "images"

    cats = load_categories(polyvore_dir)
    meta = load_metadata(polyvore_dir)
    print(f"categories: {len(cats)} | items in metadata: {len(meta)}")

    # Resolve items per gender (balanced), capping each gender at --per-gender.
    per_gender = args.per_gender if args.per_gender else 10 ** 9
    rows_by_gender = {"male": [], "female": []}
    for item_id, info in meta.items():
        cid = str(info.get("category_id") or info.get("semantic_category") or "")
        cat = cats.get(cid)
        if not cat:
            continue
        g = cat["gender"]
        if len(rows_by_gender[g]) >= per_gender:
            if all(len(v) >= per_gender for v in rows_by_gender.values()):
                break
            continue
        img = images_dir / f"{item_id}.jpg"
        if not img.exists():
            continue
        rows_by_gender[g].append({
            "item_id": str(item_id),
            "gender": g,
            "category": cat["main"],
            "slot": normalize_category(cat["main"] or cat["sub"]),
            "image": str(img),
            "description": cat["sub"],
        })
    print(f"resolved male={len(rows_by_gender['male'])} female={len(rows_by_gender['female'])}")

    eng = OutfitTransformerEngine()

    for gender, grp in rows_by_gender.items():
        if not grp:
            print(f"[{gender}] no items, skipping")
            continue
        print(f"[{gender}] embedding {len(grp)} items...")
        embs = []
        for i in range(0, len(grp), args.batch):
            batch = grp[i:i + args.batch]
            items = [{
                "id": r["item_id"], "category": r["category"],
                "description": r["description"],
                "image": Image.open(r["image"]).convert("RGB"),
            } for r in batch]
            embs.append(eng.embed_items(items))
            print(f"  [{gender}] {min(i + args.batch, len(grp))}/{len(grp)}", end="\r")
        mat = np.concatenate(embs, axis=0)
        np.save(out_dir / f"polyvore_{gender}_embeddings.npy", mat)
        with open(out_dir / f"polyvore_{gender}_manifest.json", "w", encoding="utf-8") as f:
            json.dump([{k: r[k] for k in ("item_id", "gender", "category", "slot", "image")} for r in grp], f)
        print(f"\n[{gender}] saved {mat.shape} -> {out_dir}")

    print("Done. Point the recommender at", out_dir)


if __name__ == "__main__":
    main()
