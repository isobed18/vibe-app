from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import yaml
from PIL import Image, UnidentifiedImageError

from pipeline.scraper.db import (
    ImageCandidate,
    connect,
    existing_hashes,
    insert_candidate,
    url_exists,
)
from pipeline.scraper.dedup import HashIndex, compute_ahash
from pipeline.scraper.strategy import DEFAULT_STRATEGY_PATH, SourceStrategy, load_source_strategy


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
)
PROBE_MIN_IMAGE_SIZE = 256


def request_json(url: str, timeout: int = 20) -> dict:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def request_text(url: str, timeout: int = 20) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="ignore")


def load_vibe_config(taxonomy_path: Path, vibe: str) -> dict:
    data = yaml.safe_load(taxonomy_path.read_text(encoding="utf-8"))
    for item in data.get("vibes", []):
        if item.get("id") == vibe:
            return dict(item)
    raise ValueError(f"unknown vibe '{vibe}' in {taxonomy_path}")


def load_vibe_queries(taxonomy_path: Path, vibe: str) -> list[str]:
    return list(load_vibe_config(taxonomy_path, vibe).get("queries", []))


def serpapi_image_urls(query: str, limit: int) -> list[dict]:
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return []

    params = urlencode(
        {
            "engine": "google_images",
            "q": query,
            "api_key": api_key,
            "ijn": 0,
        }
    )
    data = request_json(f"https://serpapi.com/search.json?{params}")
    results = []
    for item in data.get("images_results", [])[:limit]:
        url = item.get("original") or item.get("thumbnail")
        if url:
            results.append(
                {
                    "image_url": url,
                    "page_url": item.get("link", ""),
                    "title": item.get("title", ""),
                    "source": "serpapi_google_images",
                }
            )
    return results


def duckduckgo_vqd(query: str) -> str | None:
    html = request_text(f"https://duckduckgo.com/?q={quote(query)}&iar=images&iax=images&ia=images")
    match = re.search(r"vqd=['\"]?([\d-]+)['\"]?", html)
    return match.group(1) if match else None


def duckduckgo_image_urls(query: str, limit: int) -> list[dict]:
    vqd = duckduckgo_vqd(query)
    if not vqd:
        return []

    params = urlencode(
        {
            "l": "us-en",
            "o": "json",
            "q": query,
            "vqd": vqd,
            "f": ",,,",
            "p": "1",
        }
    )
    data = request_json(f"https://duckduckgo.com/i.js?{params}")
    results = []
    for item in data.get("results", [])[:limit]:
        url = item.get("image") or item.get("thumbnail")
        if url:
            results.append(
                {
                    "image_url": url,
                    "page_url": item.get("url", ""),
                    "title": item.get("title", ""),
                    "source": "duckduckgo_images",
                }
            )
    return results


def bing_image_urls(query: str, limit: int) -> list[dict]:
    html = request_text(f"https://www.bing.com/images/search?q={quote(query)}&form=HDRSC2&first=1")
    results = []
    for match in re.finditer(r"murl&quot;:&quot;(.*?)&quot;", html):
        url = match.group(1).replace("\\/", "/")
        if url:
            results.append(
                {
                    "image_url": url,
                    "page_url": "",
                    "title": "",
                    "source": "bing_images",
                }
            )
        if len(results) >= limit:
            break
    return results


def candidate_sources(query: str, limit: int, provider: str) -> list[dict]:
    if provider == "serpapi":
        return serpapi_image_urls(query, limit)
    if provider == "duckduckgo":
        print("WARNING: duckduckgo provider is probe-only; every result needs human review.")
        return duckduckgo_image_urls(query, limit)
    if provider == "bing":
        print("WARNING: bing provider is probe-only; every result needs human review.")
        return bing_image_urls(query, limit)

    results = serpapi_image_urls(query, limit)
    if results:
        return results

    raise RuntimeError(
        "No production image provider configured. Set SERPAPI_KEY or explicitly pass "
        "--provider bing/duckduckgo for a noisy probe-only scrape."
    )


def extension_from_url(url: str) -> str:
    path = url.split("?", 1)[0].lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.endswith(ext):
            return ext
    return ".jpg"


def download_image(
    url: str,
    out_dir: Path,
    min_short_side: int,
    max_aspect_ratio: float = 2.5,
    timeout: int = 25,
) -> Path | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    image_id = hashlib.sha256(url.encode("utf-8")).hexdigest()
    path = out_dir / f"{image_id}{extension_from_url(url)}"
    if path.exists():
        return path

    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            if "image" not in content_type:
                return None
            path.write_bytes(response.read())
        with Image.open(path) as image:
            width, height = image.size
            if min(width, height) < min_short_side:
                path.unlink(missing_ok=True)
                return None
            aspect = max(width, height) / max(min(width, height), 1)
            if aspect > max_aspect_ratio:
                path.unlink(missing_ok=True)
                return None
        return path
    except (HTTPError, URLError, TimeoutError, UnidentifiedImageError, OSError, http.client.InvalidURL):
        path.unlink(missing_ok=True)
        return None


def scrape_vibe(
    vibe: str,
    limit: int,
    taxonomy_path: Path,
    db_path: Path,
    data_dir: Path,
    provider: str,
    per_query_delay: float,
    strategy: SourceStrategy | None = None,
    query_mode: str = "taxonomy",
    training_mode: bool = False,
) -> dict:
    vibe_config = load_vibe_config(taxonomy_path, vibe)
    if query_mode == "strategy" and strategy:
        vibe_name = str(vibe_config.get("display_name") or vibe).lower().replace("_", " ")
        queries = strategy.build_queries(vibe_name)
    else:
        queries = list(vibe_config.get("queries", []))
    conn = connect(db_path)
    hash_index = HashIndex(existing_hashes(conn))
    summary = {
        "seen": 0,
        "downloaded": 0,
        "inserted": 0,
        "duplicates": 0,
        "filtered": 0,
        "failed": 0,
    }

    min_short_side = (
        int(strategy.raw.get("default_training_min_short_side", 512))
        if strategy and training_mode
        else int(strategy.raw.get("default_probe_min_short_side", PROBE_MIN_IMAGE_SIZE))
        if strategy
        else PROBE_MIN_IMAGE_SIZE
    )

    per_query_limit = max(1, limit // max(1, len(queries)) + 1)
    for query in queries:
        print(f"Searching: {query}")
        try:
            results = candidate_sources(query, per_query_limit, provider)
        except Exception as exc:
            print(f"Search failed for '{query}': {exc}")
            summary["failed"] += 1
            continue

        for result in results:
            if summary["inserted"] >= limit:
                break

            image_url = result["image_url"]
            summary["seen"] += 1
            if strategy and strategy.title_is_rejected(result.get("title")):
                summary["filtered"] += 1
                continue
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
                source=result["source"],
                source_query=query,
                proposed_vibe=vibe,
                phash=phash,
                description=result.get("title") or None,
            )
            if insert_candidate(conn, candidate, auto_commit=False):
                summary["inserted"] += 1

        time.sleep(per_query_delay)

    conn.commit()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vibe", required=True)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument(
        "--provider",
        choices=["auto", "serpapi", "bing", "duckduckgo"],
        default="auto",
    )
    parser.add_argument("--taxonomy", type=Path, default=Path("pipeline/taxonomy/vibes.yaml"))
    parser.add_argument("--db", type=Path, default=Path(os.getenv("SCRAPER_DB_PATH", "data/scraper.db")))
    parser.add_argument("--data-dir", type=Path, default=Path(os.getenv("SCRAPER_DATA_DIR", "data/raw")))
    parser.add_argument("--per-query-delay", type=float, default=1.5)
    parser.add_argument("--strategy", type=Path, default=DEFAULT_STRATEGY_PATH)
    parser.add_argument("--query-mode", choices=["taxonomy", "strategy"], default="strategy")
    parser.add_argument("--training-mode", action="store_true")
    args = parser.parse_args()

    strategy = load_source_strategy(args.strategy)
    summary = scrape_vibe(
        vibe=args.vibe,
        limit=args.limit,
        taxonomy_path=args.taxonomy,
        db_path=args.db,
        data_dir=args.data_dir,
        provider=args.provider,
        per_query_delay=args.per_query_delay,
        strategy=strategy,
        query_mode=args.query_mode,
        training_mode=args.training_mode,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
