from __future__ import annotations

import argparse
import html
from pathlib import Path

from pipeline.scraper.db import connect, rows_for_review


def image_src(local_path: str) -> str:
    path = Path(local_path).resolve()
    return path.as_uri()


def render_card(row) -> str:
    title = html.escape(row["description"] or row["source_query"] or "")
    source = html.escape(row["source"])
    query = html.escape(row["source_query"] or "")
    vibe = html.escape(row["proposed_vibe"])
    url = html.escape(row["url"])
    return f"""
    <article class="card">
      <img src="{image_src(row['local_path'])}" loading="lazy" alt="{title}">
      <div class="meta">
        <strong>{vibe}</strong>
        <span>{source}</span>
        <span>{query}</span>
        <a href="{url}" target="_blank" rel="noreferrer">source image</a>
      </div>
    </article>
    """


def export_review_html(db_path: Path, output_path: Path, vibe: str | None, limit: int) -> int:
    conn = connect(db_path)
    rows = rows_for_review(conn, vibe=vibe, limit=limit)
    cards = "\n".join(render_card(row) for row in rows)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Vibe Scrape Review</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; background: #f7f7f4; color: #181818; }}
    h1 {{ font-size: 22px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }}
    .card {{ background: white; border: 1px solid #ddd; border-radius: 6px; overflow: hidden; }}
    img {{ width: 100%; height: 280px; object-fit: cover; background: #eee; display: block; }}
    .meta {{ display: grid; gap: 6px; padding: 10px; font-size: 13px; }}
    a {{ color: #2457a6; overflow-wrap: anywhere; }}
  </style>
</head>
<body>
  <h1>Vibe Scrape Review</h1>
  <p>{len(rows)} pending candidates. This is an audit view, not an approval layer.</p>
  <main class="grid">
    {cards}
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/scraper.db"))
    parser.add_argument("--output", type=Path, default=Path("data/review/scrape_review.html"))
    parser.add_argument("--vibe")
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()

    count = export_review_html(args.db, args.output, args.vibe, args.limit)
    print(f"Exported {count} candidates to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
