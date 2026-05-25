from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from pipeline.scraper.pinterest_gallerydl_scraper import scrape_pinterest_search


def run_continuous_scrape(
    vibes: list[str],
    per_vibe_limit: int,
    db_path: Path,
    data_dir: Path,
    sleep_minutes: float,
    max_cycles: int,
    jitter_seconds: int,
) -> None:
    cycle = 0
    while max_cycles <= 0 or cycle < max_cycles:
        cycle += 1
        random.shuffle(vibes)
        for vibe in vibes:
            started = time.strftime("%Y-%m-%d %H:%M:%S")
            try:
                summary = scrape_pinterest_search(
                    vibe=vibe,
                    limit=per_vibe_limit,
                    taxonomy_path=Path("pipeline/taxonomy/vibes.yaml"),
                    db_path=db_path,
                    data_dir=data_dir,
                    min_short_side=300,
                )
                print(json.dumps({"cycle": cycle, "started": started, "vibe": vibe, **summary}), flush=True)
            except Exception as exc:
                print(json.dumps({"cycle": cycle, "started": started, "vibe": vibe, "error": str(exc)}), flush=True)
            delay = sleep_minutes * 60 + random.randint(0, max(jitter_seconds, 0))
            time.sleep(delay)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--vibes",
        nargs="+",
        default=["old_money", "preppy", "quiet_luxury", "dark_academia", "clean_girl"],
    )
    parser.add_argument("--per-vibe-limit", type=int, default=10)
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--sleep-minutes", type=float, default=20)
    parser.add_argument("--jitter-seconds", type=int, default=180)
    parser.add_argument("--max-cycles", type=int, default=0)
    args = parser.parse_args()

    run_continuous_scrape(
        vibes=args.vibes,
        per_vibe_limit=args.per_vibe_limit,
        db_path=args.db,
        data_dir=args.data_dir,
        sleep_minutes=args.sleep_minutes,
        max_cycles=args.max_cycles,
        jitter_seconds=args.jitter_seconds,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

