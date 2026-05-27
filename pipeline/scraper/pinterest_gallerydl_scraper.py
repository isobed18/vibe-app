from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from urllib.parse import quote

from pipeline.scraper.db import ImageCandidate, connect, existing_hashes, insert_candidate, url_exists
from pipeline.scraper.dedup import HashIndex, compute_ahash
from pipeline.scraper.style_image_scraper import download_image, load_vibe_config
from pipeline.scraper.strategy import DEFAULT_STRATEGY_PATH, load_source_strategy


def gallery_dl_urls(search_url: str, limit: int, timeout: int = 90) -> list[str]:
    command = ["gallery-dl", "-g", "--range", f"1-{limit}", search_url]
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return [
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip().startswith("http")
    ]


def pinterest_search_url(query: str) -> str:
    return f"https://www.pinterest.com/search/pins/?q={quote(query)}"


def vibe_search_name(vibe: str, taxonomy_path: Path) -> str:
    try:
        vibe_config = load_vibe_config(taxonomy_path, vibe)
        return str(vibe_config.get("display_name") or vibe).lower().replace("_", " ")
    except ValueError:
        # Expansion labels can be scraped before they are promoted to taxonomy.
        return vibe.lower().replace("_", " ")


def build_pinterest_queries(vibe: str, taxonomy_path: Path, strategy_path: Path) -> list[str]:
    strategy = load_source_strategy(strategy_path)
    if vibe.startswith("mens_"):
        base_style = vibe_search_name(vibe.removeprefix("mens_"), taxonomy_path)
        return [
            f"men's {base_style} outfit",
            f"menswear {base_style} outfit",
            f"male {base_style} fashion",
            f"{base_style} outfit men",
            f"{base_style} style men",
        ]
    if vibe.endswith("_men"):
        base_style = vibe_search_name(vibe.removesuffix("_men"), taxonomy_path)
        return [
            f"men's {base_style} outfit",
            f"menswear {base_style} outfit",
            f"male {base_style} fashion",
            f"{base_style} outfit men",
            f"{base_style} style men",
        ]
    if vibe.endswith("_women"):
        base_style = vibe_search_name(vibe.removesuffix("_women"), taxonomy_path)
        return [
            f"women's {base_style} outfit",
            f"womenswear {base_style} outfit",
            f"female {base_style} fashion",
            f"{base_style} outfit women",
            f"{base_style} style women",
        ]
    alias_queries = {
        "quiet_streetwear": [
            "minimal streetwear outfit",
            "quiet luxury streetwear outfit",
            "clean streetwear outfit",
            "minimalist streetwear outfit",
            "understated streetwear outfit",
        ],
        "clean_minimal": [
            "clean minimalist outfit",
            "minimal clean outfit",
            "clean minimal fashion outfit",
            "minimalist full body outfit",
            "clean neutral outfit",
        ],
        "academia": [
            "academia aesthetic outfit",
            "academic style outfit",
            "university academia outfit",
            "dark academia outfit",
            "light academia outfit",
        ],
    }
    if vibe in alias_queries:
        return alias_queries[vibe]
    vibe_name = vibe_search_name(vibe, taxonomy_path)
    return strategy.build_queries(vibe_name)


def scrape_pinterest_search(
    vibe: str,
    limit: int,
    taxonomy_path: Path,
    db_path: Path,
    data_dir: Path,
    strategy_path: Path = DEFAULT_STRATEGY_PATH,
    min_short_side: int = 300,
) -> dict:
    queries = build_pinterest_queries(vibe, taxonomy_path, strategy_path)
    conn = connect(db_path)
    hash_index = HashIndex(existing_hashes(conn))
    summary = {"seen": 0, "downloaded": 0, "inserted": 0, "duplicates": 0, "failed": 0}

    per_query_limit = max(1, limit // max(1, len(queries)) + 1)
    for query in queries:
        if summary["inserted"] >= limit:
            break
        search_url = pinterest_search_url(query)
        try:
            urls = gallery_dl_urls(search_url, per_query_limit)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(f"gallery-dl failed for {query}: {exc}")
            summary["failed"] += 1
            continue

        for image_url in urls:
            if summary["inserted"] >= limit:
                break
            summary["seen"] += 1
            if url_exists(conn, image_url):
                summary["duplicates"] += 1
                continue
            local_path = download_image(image_url, data_dir / vibe, min_short_side=min_short_side)
            if not local_path:
                summary["failed"] += 1
                continue
            phash = compute_ahash(local_path)
            if hash_index.is_near_duplicate(phash):
                local_path.unlink(missing_ok=True)
                summary["duplicates"] += 1
                continue
            hash_index.add(phash)
            summary["downloaded"] += 1
            candidate = ImageCandidate(
                id=local_path.stem,
                url=image_url,
                local_path=str(local_path),
                source="pinterest_gallerydl",
                source_query=query,
                proposed_vibe=vibe,
                phash=phash,
            )
            if insert_candidate(conn, candidate, auto_commit=False):
                summary["inserted"] += 1

    conn.commit()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vibe", required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--taxonomy", type=Path, default=Path("pipeline/taxonomy/vibes.yaml"))
    parser.add_argument("--strategy", type=Path, default=DEFAULT_STRATEGY_PATH)
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--min-short-side", type=int, default=300)
    args = parser.parse_args()

    result = scrape_pinterest_search(
        vibe=args.vibe,
        limit=args.limit,
        taxonomy_path=args.taxonomy,
        db_path=args.db,
        data_dir=args.data_dir,
        strategy_path=args.strategy,
        min_short_side=args.min_short_side,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
