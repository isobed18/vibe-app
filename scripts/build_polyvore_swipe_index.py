"""Build an Outfit Transformer index from the app's Polyvore swipe catalog.

This is a compact runtime index for local/demo recommendations. It uses
`services/ai-service/data/polyvore_swipe/manifest.json` plus the matching images
and writes the files expected by `/ai/wardrobe/recommend/polyvore`:

    polyvore_female_embeddings.npy
    polyvore_female_manifest.json
    polyvore_female_meta.json
    polyvore_male_embeddings.npy
    polyvore_male_manifest.json
    polyvore_male_meta.json

For the larger original Polyvore dataset, keep using `scripts/polyvore_ingest.py`.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
for path in [
    ROOT,
    ROOT / "services/ai-service",
    ROOT / "outfit-transformer",
]:
    text = str(path)
    if text not in sys.path:
        sys.path.insert(0, text)

from ai_svc.core.outfit_transformer_engine import OutfitTransformerEngine, normalize_category  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--catalog-dir",
        default=str(ROOT / "services/ai-service/data/polyvore_swipe"),
        help="Polyvore swipe catalog directory with manifest.json",
    )
    parser.add_argument(
        "--out",
        default=str(ROOT / "data/polyvore_outfits/precomputed_ot"),
        help="Output index directory used by POLYVORE_OT_INDEX",
    )
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--limit-per-gender", type=int, default=0, help="0 means all")
    parser.add_argument("--backend", choices=["auto", "outfit_transformer", "lightweight"], default="outfit_transformer")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    catalog_dir = Path(args.catalog_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = catalog_dir / "manifest.json"
    raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    rows_by_gender: dict[str, list[dict]] = {"female": [], "male": []}
    for rel_path, meta in raw_manifest.items():
        gender = str(meta.get("gender") or "").lower()
        if gender not in rows_by_gender:
            continue
        if args.limit_per_gender and len(rows_by_gender[gender]) >= args.limit_per_gender:
            continue
        image_path = catalog_dir / rel_path
        if not image_path.exists():
            continue
        item_id = image_path.stem
        category = str(meta.get("category") or "")
        rows_by_gender[gender].append({
            "item_id": item_id,
            "gender": gender,
            "category": category,
            "slot": normalize_category(category),
            "image": str(image_path),
            "description": str(meta.get("description") or meta.get("name") or category),
        })

    print("resolved", {gender: len(rows) for gender, rows in rows_by_gender.items()})
    engine = OutfitTransformerEngine(repo_dir=os.getenv("OUTFIT_TRANSFORMER_DIR"))

    for gender, rows in rows_by_gender.items():
        if not rows:
            continue
        embs = []
        for idx in range(0, len(rows), args.batch):
            batch = rows[idx:idx + args.batch]
            items = []
            for row in batch:
                with Image.open(row["image"]) as img:
                    items.append({
                        "id": row["item_id"],
                        "category": row["category"],
                        "description": row["description"],
                        "image": img.convert("RGB").copy(),
                    })
            if args.backend == "lightweight":
                chunk = engine.embed_items_lightweight(items)
            else:
                chunk = engine.embed_items(items, chunk=args.batch)
                if args.backend == "outfit_transformer" and engine.last_embedding_backend != "outfit_transformer":
                    raise SystemExit("Outfit Transformer backend unavailable; refusing to build lightweight index.")
            embs.append(chunk)
            print(f"[{gender}] {min(idx + args.batch, len(rows))}/{len(rows)}", end="\r")

        mat = np.concatenate(embs, axis=0).astype("float32")
        np.save(out_dir / f"polyvore_{gender}_embeddings.npy", mat)
        (out_dir / f"polyvore_{gender}_manifest.json").write_text(
            json.dumps([
                {key: row[key] for key in ("item_id", "gender", "category", "slot", "image")}
                for row in rows
            ]),
            encoding="utf-8",
        )
        (out_dir / f"polyvore_{gender}_meta.json").write_text(
            json.dumps({
                "backend": engine.last_embedding_backend,
                "embedding_dim": int(mat.shape[1]),
                "count": int(mat.shape[0]),
                "catalog_dir": str(catalog_dir),
                "outfit_transformer_dir": str(engine.repo_dir),
            }, indent=2),
            encoding="utf-8",
        )
        print(f"\n[{gender}] saved {mat.shape} via {engine.last_embedding_backend} -> {out_dir}")

    print("Done. Set POLYVORE_OT_INDEX to", out_dir)


if __name__ == "__main__":
    main()
