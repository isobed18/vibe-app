from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline.scraper.db import connect, mark_review_status


def review_batch(
    db_path: Path,
    status: str,
    vibe: str | None,
    limit: int,
    reviewed_by: str,
) -> dict:
    conn = connect(db_path)
    filters = ["status = 'pending'"]
    params: list[str | int] = []
    if vibe:
        filters.append("proposed_vibe = ?")
        params.append(vibe)
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT id, proposed_vibe
        FROM images
        WHERE {" AND ".join(filters)}
        ORDER BY created_at
        LIMIT ?
        """,
        params,
    ).fetchall()

    for row in rows:
        final_vibe = row["proposed_vibe"] if status == "approved" else None
        mark_review_status(
            conn,
            image_id=row["id"],
            status=status,
            final_vibe=final_vibe,
            reviewed_by=reviewed_by,
        )
    return {"updated": len(rows), "status": status, "vibe": vibe}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--status", choices=["approved", "rejected", "ambiguous"], required=True)
    parser.add_argument("--vibe")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--reviewed-by", default="manual_cli")
    args = parser.parse_args()

    print(json.dumps(review_batch(args.db, args.status, args.vibe, args.limit, args.reviewed_by), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

