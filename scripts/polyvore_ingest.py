"""
Build a gender-split Polyvore item index for wardrobe recommendations.

The production path embeds items with the external outfit-transformer repo and
its checkpoints. For local smoke tests, --backend auto falls back to a small
deterministic embedding when torch/checkpoints are missing, so the API flow can
be tested before full model setup.

Usage:
    python -m scripts.polyvore_ingest ^
        --polyvore-dir "%POLYVORE_DIR%" ^
        --out "%POLYVORE_OT_INDEX%" ^
        --per-gender 50
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_path_candidates = [
    str(PROJECT_ROOT),
    str(PROJECT_ROOT / "services/ai-service"),
    str(PROJECT_ROOT / "outfit-transformer"),
]
if os.getenv("OUTFIT_TRANSFORMER_DIR"):
    _path_candidates.append(os.environ["OUTFIT_TRANSFORMER_DIR"])
for path in _path_candidates:
    if path not in sys.path:
        sys.path.insert(0, path)


def default_polyvore_dir() -> Path:
    return Path(os.getenv("POLYVORE_DIR") or PROJECT_ROOT / "data" / "polyvore_outfits")


def default_polyvore_index(polyvore_dir: Path) -> Path:
    return Path(os.getenv("POLYVORE_OT_INDEX") or polyvore_dir / "precomputed_ot")


def load_categories(polyvore_dir: Path) -> dict:
    """category_id -> {'sub': str, 'main': str, 'gender': 'male'|'female'}."""
    out = {}
    with open(polyvore_dir / "categories.csv", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        for row in reader:
            if len(row) < 3 or row[0].strip().lower() == "category_id":
                continue
            cid, sub, main = row[0].strip(), row[1].strip(), row[2].strip()
            gender = "male" if sub.lower().startswith("male") else "female"
            out[cid] = {"sub": sub, "main": main.lower(), "gender": gender}
    return out


def load_metadata(polyvore_dir: Path) -> dict:
    with open(polyvore_dir / "polyvore_item_metadata.json", encoding="utf-8") as handle:
        return json.load(handle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--polyvore-dir", default=str(default_polyvore_dir()))
    parser.add_argument("--out", default=None, help="output dir (default: <polyvore>/precomputed_ot)")
    parser.add_argument("--per-gender", type=int, default=2000, help="max items per gender (0 = all)")
    parser.add_argument(
        "--per-slot", type=int, default=0,
        help="balanced cap per gender+slot (0 = no slot balancing). When set, items are "
             "collected per taxonomy slot so one dominant class (e.g. shoes) cannot "
             "crowd out the others.",
    )
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument(
        "--backend",
        choices=["auto", "outfit_transformer", "lightweight"],
        default="auto",
        help="auto uses Outfit Transformer when available and falls back to lightweight embeddings",
    )
    args = parser.parse_args()

    import numpy as np
    from PIL import Image
    from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine, normalize_category

    polyvore_dir = Path(args.polyvore_dir)
    out_dir = Path(args.out) if args.out else default_polyvore_index(polyvore_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    images_dir = polyvore_dir / "images"

    cats = load_categories(polyvore_dir)
    meta = load_metadata(polyvore_dir)
    print(f"categories: {len(cats)} | items in metadata: {len(meta)}")

    per_gender = args.per_gender if args.per_gender else 10**9
    per_slot = args.per_slot if args.per_slot else 10**9
    rows_by_gender = {"male": [], "female": []}
    slot_counts: dict[tuple, int] = {}
    for item_id, info in meta.items():
        cid = str(info.get("category_id") or info.get("semantic_category") or "")
        cat = cats.get(cid)
        if not cat:
            continue
        gender = cat["gender"]
        if len(rows_by_gender[gender]) >= per_gender:
            continue
        slot = normalize_category(cat["main"] or cat["sub"])
        if slot_counts.get((gender, slot), 0) >= per_slot:
            continue
        img = images_dir / f"{item_id}.jpg"
        if not img.exists():
            continue
        slot_counts[(gender, slot)] = slot_counts.get((gender, slot), 0) + 1
        rows_by_gender[gender].append({
            "item_id": str(item_id),
            "gender": gender,
            "category": cat["main"],
            "slot": slot,
            "image": str(img),
            "description": cat["sub"],
        })
    print(f"resolved male={len(rows_by_gender['male'])} female={len(rows_by_gender['female'])}")
    for (gender, slot), count in sorted(slot_counts.items()):
        print(f"  {gender}/{slot}: {count}")

    eng = OutfitTransformerEngine()

    for gender, group in rows_by_gender.items():
        if not group:
            print(f"[{gender}] no items, skipping")
            continue
        print(f"[{gender}] embedding {len(group)} items...")
        embs = []
        for idx in range(0, len(group), args.batch):
            batch = group[idx:idx + args.batch]
            items = [{
                "id": row["item_id"],
                "category": row["category"],
                "description": row["description"],
                "image": Image.open(row["image"]).convert("RGB"),
            } for row in batch]
            if args.backend == "lightweight":
                chunk_emb = eng.embed_items_lightweight(items)
            else:
                chunk_emb = eng.embed_items(items)
                if args.backend == "outfit_transformer" and eng.last_embedding_backend != "outfit_transformer":
                    raise SystemExit(
                        "Outfit Transformer backend was requested but is unavailable. "
                        "Set OUTFIT_TRANSFORMER_DIR and install torch/checkpoints, or use --backend auto."
                    )
            embs.append(chunk_emb)
            print(f"  [{gender}] {min(idx + args.batch, len(group))}/{len(group)}", end="\r")

        mat = np.concatenate(embs, axis=0)
        backend = eng.last_embedding_backend
        np.save(out_dir / f"polyvore_{gender}_embeddings.npy", mat)
        with open(out_dir / f"polyvore_{gender}_manifest.json", "w", encoding="utf-8") as handle:
            json.dump([
                {key: row[key] for key in ("item_id", "gender", "category", "slot", "image")}
                for row in group
            ], handle)
        with open(out_dir / f"polyvore_{gender}_meta.json", "w", encoding="utf-8") as handle:
            json.dump({
                "backend": backend,
                "embedding_dim": int(mat.shape[1]) if mat.ndim == 2 else 0,
                "count": int(mat.shape[0]) if mat.ndim == 2 else 0,
                "polyvore_dir": str(polyvore_dir),
                "outfit_transformer_dir": os.getenv("OUTFIT_TRANSFORMER_DIR")
                or str(PROJECT_ROOT / "outfit-transformer"),
            }, handle, indent=2)
        print(f"\n[{gender}] saved {mat.shape} via {backend} -> {out_dir}")

    print("Done. Point POLYVORE_OT_INDEX at", out_dir)


if __name__ == "__main__":
    main()
