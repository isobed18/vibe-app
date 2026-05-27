from __future__ import annotations

import argparse
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_DB_PATH = Path("data/scraper.db")


SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id TEXT PRIMARY KEY,
    url TEXT UNIQUE NOT NULL,
    local_path TEXT,
    source TEXT NOT NULL,
    source_query TEXT,
    proposed_vibe TEXT NOT NULL,
    final_vibe TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    description TEXT,
    clothing_type TEXT,
    gender_presentation TEXT,
    taxonomy_json TEXT,
    items_json TEXT,
    phash TEXT,
    reviewed_by TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_images_status ON images(status);
CREATE INDEX IF NOT EXISTS idx_images_vibe ON images(proposed_vibe, final_vibe);
CREATE INDEX IF NOT EXISTS idx_images_source ON images(source);
"""


@dataclass(frozen=True)
class ImageCandidate:
    id: str
    url: str
    local_path: str
    source: str
    source_query: str
    proposed_vibe: str
    phash: str | None = None
    description: str | None = None
    clothing_type: str | None = None
    gender_presentation: str | None = None
    taxonomy_json: str | None = None
    items_json: str | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    ensure_columns(conn)
    conn.commit()
    return conn


def ensure_columns(conn: sqlite3.Connection) -> None:
    existing = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(images)").fetchall()
    }
    columns = {
        "gender_presentation": "TEXT",
        "taxonomy_json": "TEXT",
        "items_json": "TEXT",
    }
    for name, column_type in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE images ADD COLUMN {name} {column_type}")


def insert_candidate(conn: sqlite3.Connection, candidate: ImageCandidate, auto_commit: bool = True) -> bool:
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO images (
            id, url, local_path, source, source_query, proposed_vibe,
            phash, description, clothing_type, gender_presentation,
            taxonomy_json, items_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            candidate.id,
            candidate.url,
            candidate.local_path,
            candidate.source,
            candidate.source_query,
            candidate.proposed_vibe,
            candidate.phash,
            candidate.description,
            candidate.clothing_type,
            candidate.gender_presentation,
            candidate.taxonomy_json,
            candidate.items_json,
            utc_now(),
        ),
    )
    if auto_commit:
        conn.commit()
    return cursor.rowcount == 1


def non_rejected_local_paths(conn: sqlite3.Connection, vibe: str | None = None) -> set[str]:
    """Return local_path set for images not rejected — used to filter segmentation input."""
    filters = ["status != 'rejected'", "local_path IS NOT NULL"]
    params: list[str] = []
    if vibe:
        filters.append("proposed_vibe = ?")
        params.append(vibe)
    rows = conn.execute(
        f"SELECT local_path FROM images WHERE {' AND '.join(filters)}",
        params,
    ).fetchall()
    return {row["local_path"] for row in rows}


def existing_hashes(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT phash FROM images WHERE phash IS NOT NULL AND status != 'rejected'"
    ).fetchall()
    return [row["phash"] for row in rows]


def url_exists(conn: sqlite3.Connection, url: str) -> bool:
    row = conn.execute("SELECT 1 FROM images WHERE url = ? LIMIT 1", (url,)).fetchone()
    return row is not None


def stats(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT source, proposed_vibe, status, COUNT(*) AS count
        FROM images
        GROUP BY source, proposed_vibe, status
        ORDER BY source, proposed_vibe, status
        """
    ).fetchall()


def rows_for_review(
    conn: sqlite3.Connection,
    vibe: str | None = None,
    status: str = "pending",
    limit: int = 200,
) -> list[sqlite3.Row]:
    filters = ["status = ?"]
    params: list[str | int] = [status]
    if vibe:
        filters.append("proposed_vibe = ?")
        params.append(vibe)
    params.append(limit)

    return conn.execute(
        f"""
        SELECT id, url, local_path, source, source_query, proposed_vibe, description, created_at
        FROM images
        WHERE {" AND ".join(filters)}
        ORDER BY created_at DESC
        LIMIT ?
        """,
        params,
    ).fetchall()


def pending_rows(
    conn: sqlite3.Connection,
    vibe: str | None = None,
    limit: int = 100,
) -> list[sqlite3.Row]:
    return rows_for_review(conn, vibe=vibe, status="pending", limit=limit)


def update_vlm_fields(
    conn: sqlite3.Connection,
    image_id: str,
    description: str | None = None,
    clothing_type: str | None = None,
    gender_presentation: str | None = None,
    taxonomy_json: str | None = None,
    items_json: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE images
        SET description = COALESCE(?, description),
            clothing_type = COALESCE(?, clothing_type),
            gender_presentation = COALESCE(?, gender_presentation),
            taxonomy_json = COALESCE(?, taxonomy_json),
            items_json = COALESCE(?, items_json)
        WHERE id = ?
        """,
        (description, clothing_type, gender_presentation, taxonomy_json, items_json, image_id),
    )
    conn.commit()


def mark_review_status(
    conn: sqlite3.Connection,
    image_id: str,
    status: str,
    final_vibe: str | None = None,
    reviewed_by: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE images
        SET status = ?,
            final_vibe = COALESCE(?, final_vibe),
            reviewed_by = COALESCE(?, reviewed_by),
            reviewed_at = ?
        WHERE id = ?
        """,
        (status, final_vibe, reviewed_by, utc_now(), image_id),
    )
    conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args()

    conn = connect(args.db)
    if args.stats:
        for row in stats(conn):
            print(
                f"{row['source']:14} {row['proposed_vibe']:18} "
                f"{row['status']:10} {row['count']}"
            )
    else:
        print(f"Initialized {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
