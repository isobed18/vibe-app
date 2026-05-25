from __future__ import annotations

import argparse
import json
import random
import shutil
from collections import defaultdict
from pathlib import Path

from pipeline.scraper.db import connect


def approved_rows(conn) -> list:
    return conn.execute(
        """
        SELECT id, local_path, source, source_query, proposed_vibe, final_vibe,
               description, clothing_type, gender_presentation, taxonomy_json, items_json
        FROM images
        WHERE status = 'approved'
          AND local_path IS NOT NULL
          AND COALESCE(final_vibe, proposed_vibe) IS NOT NULL
        ORDER BY created_at
        """
    ).fetchall()


def split_name(index: int, total: int) -> str:
    ratio = index / max(total, 1)
    if ratio < 0.8:
        return "train"
    if ratio < 0.9:
        return "valid"
    return "test"


def export_dataset(db_path: Path, output_dir: Path, min_per_vibe: int, seed: int = 42) -> dict:
    conn = connect(db_path)
    rows = [row for row in approved_rows(conn) if Path(row["local_path"]).exists()]
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["final_vibe"] or row["proposed_vibe"]].append(row)

    eligible = {vibe: items for vibe, items in grouped.items() if len(items) >= min_per_vibe}
    output_dir.mkdir(parents=True, exist_ok=True)
    images_dir = output_dir / "images"
    images_dir.mkdir(exist_ok=True)

    handles = {
        name: (output_dir / f"{name}.jsonl").open("w", encoding="utf-8")
        for name in ("train", "valid", "test")
    }
    counts = {"train": 0, "valid": 0, "test": 0}

    rng = random.Random(seed)
    try:
        for vibe, items in sorted(eligible.items()):
            rng.shuffle(items)
            total = len(items)
            for index, row in enumerate(items):
                src = Path(row["local_path"])
                dst = images_dir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)
                split = split_name(index, total)
                record = {
                    "image_path": str(dst.relative_to(output_dir)).replace("\\", "/"),
                    "vibe": vibe,
                    "label": 1,
                    "description": row["description"],
                    "clothing_type": row["clothing_type"],
                    "gender_presentation": row["gender_presentation"],
                    "taxonomy": json.loads(row["taxonomy_json"]) if row["taxonomy_json"] else None,
                    "items": json.loads(row["items_json"]) if row["items_json"] else None,
                    "source": row["source"],
                    "source_query": row["source_query"],
                    "review_status": "approved",
                }
                handles[split].write(json.dumps(record, ensure_ascii=False) + "\n")
                counts[split] += 1
    finally:
        for handle in handles.values():
            handle.close()

    manifest = {
        "db_path": str(db_path),
        "output_dir": str(output_dir),
        "min_per_vibe": min_per_vibe,
        "eligible_vibes": {vibe: len(items) for vibe, items in eligible.items()},
        "skipped_vibes": {
            vibe: len(items)
            for vibe, items in grouped.items()
            if vibe not in eligible
        },
        "splits": counts,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--output", type=Path, default=Path("dataset/vibe_v1"))
    parser.add_argument("--min-per-vibe", type=int, default=300)
    args = parser.parse_args()

    print(json.dumps(export_dataset(args.db, args.output, args.min_per_vibe), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
