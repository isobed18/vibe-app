from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from pipeline.scraper.db import ImageCandidate, connect, existing_hashes, insert_candidate, url_exists
from pipeline.scraper.dedup import compute_ahash, is_near_duplicate
from pipeline.scraper.style_image_scraper import download_image


def load_sources(path: Path) -> list[dict]:
    if path.suffix.lower() == ".jsonl":
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    raise ValueError("manual source file must be .jsonl or .csv")


def scrape_manual_sources(
    sources_path: Path,
    db_path: Path,
    data_dir: Path,
    min_short_side: int = 300,
) -> dict:
    rows = load_sources(sources_path)
    conn = connect(db_path)
    hashes = existing_hashes(conn)
    summary = {"seen": 0, "downloaded": 0, "inserted": 0, "duplicates": 0, "failed": 0}

    for row in rows:
        vibe = row["vibe"]
        image_url = row["image_url"]
        summary["seen"] += 1
        if url_exists(conn, image_url):
            summary["duplicates"] += 1
            continue
        local_path = download_image(image_url, data_dir / vibe, min_short_side=min_short_side)
        if not local_path:
            summary["failed"] += 1
            continue
        phash = compute_ahash(local_path)
        if is_near_duplicate(phash, hashes):
            local_path.unlink(missing_ok=True)
            summary["duplicates"] += 1
            continue
        hashes.append(phash)
        summary["downloaded"] += 1
        candidate = ImageCandidate(
            id=local_path.stem,
            url=image_url,
            local_path=str(local_path),
            source=row.get("source") or "manual_curated",
            source_query=row.get("source_query") or row.get("query") or "manual_curated",
            proposed_vibe=vibe,
            phash=phash,
            description=row.get("title") or None,
        )
        if insert_candidate(conn, candidate):
            summary["inserted"] += 1

    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--min-short-side", type=int, default=300)
    args = parser.parse_args()

    print(
        json.dumps(
            scrape_manual_sources(args.sources, args.db, args.data_dir, args.min_short_side),
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

