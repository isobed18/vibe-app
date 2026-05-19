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


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def insert_candidate(conn: sqlite3.Connection, candidate: ImageCandidate) -> bool:
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO images (
            id, url, local_path, source, source_query, proposed_vibe,
            phash, description, clothing_type, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            utc_now(),
        ),
    )
    conn.commit()
    return cursor.rowcount == 1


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
