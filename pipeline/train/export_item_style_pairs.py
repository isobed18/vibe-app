from __future__ import annotations

import argparse
import json
import random
import sqlite3
from pathlib import Path

from pipeline.scraper.db import connect


def load_approved_rows(db_path: Path) -> list[sqlite3.Row]:
    conn = connect(db_path)
    return conn.execute(
        """
        SELECT id, local_path, final_vibe, proposed_vibe, items_json, taxonomy_json, description
        FROM images
        WHERE status = 'approved'
          AND items_json IS NOT NULL
          AND COALESCE(final_vibe, proposed_vibe) IS NOT NULL
        ORDER BY created_at
        """
    ).fetchall()


def export_item_style_pairs(db_path: Path, output: Path, seed: int = 42) -> dict:
    rows = load_approved_rows(db_path)
    vibes = sorted({row["final_vibe"] or row["proposed_vibe"] for row in rows})
    rng = random.Random(seed)
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0

    with output.open("w", encoding="utf-8") as handle:
        for row in rows:
            true_vibe = row["final_vibe"] or row["proposed_vibe"]
            items = json.loads(row["items_json"])
            taxonomy = json.loads(row["taxonomy_json"]) if row["taxonomy_json"] else None
            base = {
                "image_id": row["id"],
                "image_path": row["local_path"],
                "true_vibe": true_vibe,
                "items": items,
                "taxonomy": taxonomy,
                "description": row["description"],
            }
            handle.write(
                json.dumps(
                    {
                        **base,
                        "requested_vibe": true_vibe,
                        "label": "compatible",
                        "task": "item_set_style_fit",
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            count += 1

            negatives = [vibe for vibe in vibes if vibe != true_vibe]
            if negatives:
                handle.write(
                    json.dumps(
                        {
                            **base,
                            "requested_vibe": rng.choice(negatives),
                            "label": "non_compatible",
                            "task": "item_set_style_fit",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                count += 1

    return {"rows_in": len(rows), "pairs_out": count, "output": str(output)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--output", type=Path, default=Path("dataset/vibe_v1/item_style_pairs.jsonl"))
    args = parser.parse_args()

    print(json.dumps(export_item_style_pairs(args.db, args.output), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

