#!/usr/bin/env python3
"""A/B debug wardrobe VLM annotation on original vs processed images.

This is a diagnostic script, not a product path. It sends the same image through:

1. original image + label hint(s)
2. segmenter/processed image + label hint(s)

and writes an HTML/JSON/CSV report under logs/wardrobe_vlm_ab/. The goal is to
separate three failure modes:

- the VLM cannot understand the original image,
- the segment/crop step damages the garment evidence,
- the label hint anchors the VLM to a wrong category.

Example:
    python scripts/debug_wardrobe_vlm_ab.py \
      --images "C:\\Users\\Yusuf\\Downloads\\shoe.jpg" \
      --hints top,unknown,feet
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import mimetypes
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = PROJECT_ROOT / "logs" / "wardrobe_vlm_ab"


@dataclass
class ImageInput:
    source: str
    slug: str
    raw: bytes
    content_type: str


def _slug(value: str) -> str:
    stem = Path(value).stem if not value.startswith(("http://", "https://")) else value.rstrip("/").rsplit("/", 1)[-1]
    stem = stem or "image"
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)
    return stem[:80] or "image"


def _read_source(source: str, timeout: float) -> ImageInput:
    if source.startswith(("http://", "https://")):
        resp = httpx.get(source, timeout=timeout)
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "image/jpeg").split(";", 1)[0]
        return ImageInput(source=source, slug=_slug(source), raw=resp.content, content_type=content_type)

    path = Path(source).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {path}")
    content_type = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return ImageInput(source=str(path), slug=_slug(str(path)), raw=path.read_bytes(), content_type=content_type)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _post_json(helper_url: str, endpoint: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    resp = httpx.post(f"{helper_url.rstrip('/')}{endpoint}", json=payload, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def _segment(helper_url: str, raw: bytes, crop: bool, timeout: float) -> tuple[bytes | None, dict[str, Any] | None]:
    data = _post_json(
        helper_url,
        "/wardrobe/segment-clothes",
        {"image_b64": _b64(raw), "crop": crop},
        timeout,
    )
    image_b64 = data.get("image_b64")
    if not image_b64:
        return None, data
    return base64.b64decode(image_b64), data


def _annotate(helper_url: str, raw: bytes, label: str, name: str, timeout: float) -> dict[str, Any]:
    return _post_json(
        helper_url,
        "/wardrobe/annotate",
        {
            "image_b64": _b64(raw),
            "label": None if label == "none" else label,
            "name": name,
        },
        timeout,
    )


def _write_image(out_dir: Path, name: str, raw: bytes) -> str:
    filename = f"{name}.jpg"
    (out_dir / filename).write_bytes(raw)
    return filename


def _write_reports(out_dir: Path, rows: list[dict[str, Any]], source_files: list[dict[str, str]]) -> None:
    (out_dir / "summary.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    with (out_dir / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "image",
                "variant",
                "hint",
                "ok",
                "suggested_label",
                "suggested_name",
                "confidence",
                "style_tags",
                "colors",
                "error",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "image": row.get("image"),
                "variant": row.get("variant"),
                "hint": row.get("hint"),
                "ok": row.get("ok"),
                "suggested_label": row.get("suggested_label", ""),
                "suggested_name": row.get("suggested_name", ""),
                "confidence": row.get("confidence", ""),
                "style_tags": ", ".join(row.get("style_tags") or []),
                "colors": ", ".join(row.get("colors") or []),
                "error": row.get("error", ""),
            })

    cards: list[str] = []
    for item in source_files:
        original = html.escape(item["original"])
        processed = html.escape(item.get("processed") or "")
        processed_html = (
            f'<div><h4>processed</h4><img src="{processed}" /></div>'
            if processed
            else "<div><h4>processed</h4><p>segment failed</p></div>"
        )
        cards.append(
            f"""
            <section class="image-card">
              <h2>{html.escape(item["slug"])}</h2>
              <p class="source">{html.escape(item["source"])}</p>
              <div class="images">
                <div><h4>original</h4><img src="{original}" /></div>
                {processed_html}
              </div>
            </section>
            """
        )

    result_rows: list[str] = []
    for row in rows:
        raw_json = html.escape(json.dumps(row.get("raw") or {}, ensure_ascii=False, indent=2))
        result_rows.append(
            f"""
            <tr class="{'bad' if not row.get('ok') else ''}">
              <td>{html.escape(str(row.get('image', '')))}</td>
              <td>{html.escape(str(row.get('variant', '')))}</td>
              <td>{html.escape(str(row.get('hint', '')))}</td>
              <td>{html.escape(str(row.get('suggested_label', '')))}</td>
              <td>{html.escape(str(row.get('suggested_name', '')))}</td>
              <td>{html.escape(str(row.get('confidence', '')))}</td>
              <td>{html.escape(', '.join(row.get('style_tags') or []))}</td>
              <td>{html.escape(str(row.get('error', '')))}</td>
              <td><pre>{raw_json}</pre></td>
            </tr>
            """
        )

    html_doc = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Wardrobe VLM A/B Debug</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; background: #101010; color: #f2f2f2; }}
    .image-card {{ border: 1px solid #333; border-radius: 8px; padding: 16px; margin-bottom: 18px; }}
    .source {{ color: #aaa; font-size: 12px; word-break: break-all; }}
    .images {{ display: flex; gap: 18px; flex-wrap: wrap; }}
    img {{ max-width: 300px; max-height: 360px; background: #000; border: 1px solid #333; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
    th, td {{ border: 1px solid #333; padding: 8px; vertical-align: top; }}
    th {{ background: #202020; }}
    tr.bad {{ background: #351717; }}
    pre {{ white-space: pre-wrap; max-width: 380px; font-size: 11px; }}
  </style>
</head>
<body>
  <h1>Wardrobe VLM A/B Debug</h1>
  <p>Compare original vs processed image and label hints.</p>
  {''.join(cards)}
  <table>
    <thead>
      <tr>
        <th>image</th><th>variant</th><th>hint</th><th>label</th><th>name</th>
        <th>conf</th><th>styles</th><th>error</th><th>raw</th>
      </tr>
    </thead>
    <tbody>{''.join(result_rows)}</tbody>
  </table>
</body>
</html>
"""
    (out_dir / "report.html").write_text(html_doc, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", nargs="+", required=True, help="Local image paths or HTTP URLs.")
    parser.add_argument("--helper-url", default="http://localhost:8010", help="Host ML helper URL.")
    parser.add_argument("--hints", default="top,unknown,feet,jacket,pants,skirt,bag,dress", help="Comma-separated label hints to test. Use 'none' for null.")
    parser.add_argument("--name", default="", help="Optional name hint sent to /wardrobe/annotate.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUT_DIR), help="Base output directory.")
    parser.add_argument("--no-crop", action="store_true", help="Call segmenter with crop=false.")
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.output_dir) / timestamp
    out_dir.mkdir(parents=True, exist_ok=True)

    hints = [hint.strip().lower() for hint in args.hints.split(",") if hint.strip()]
    rows: list[dict[str, Any]] = []
    source_files: list[dict[str, str]] = []

    for source in args.images:
        try:
            image = _read_source(source, timeout=args.timeout)
        except Exception as exc:
            rows.append({"image": source, "variant": "read", "hint": "", "ok": False, "error": str(exc)})
            continue

        original_file = _write_image(out_dir, f"{image.slug}_original", image.raw)
        processed_raw: bytes | None = None
        processed_file = ""

        try:
            processed_raw, segment_meta = _segment(args.helper_url, image.raw, crop=not args.no_crop, timeout=args.timeout)
            if processed_raw:
                processed_file = _write_image(out_dir, f"{image.slug}_processed", processed_raw)
            rows.append({
                "image": image.slug,
                "variant": "segment",
                "hint": "",
                "ok": processed_raw is not None,
                "raw": segment_meta,
            })
        except Exception as exc:
            rows.append({"image": image.slug, "variant": "segment", "hint": "", "ok": False, "error": str(exc)})

        source_files.append({
            "source": image.source,
            "slug": image.slug,
            "original": original_file,
            "processed": processed_file,
        })

        variants: list[tuple[str, bytes]] = [("original", image.raw)]
        if processed_raw:
            variants.append(("processed", processed_raw))

        for variant_name, raw in variants:
            for hint in hints:
                try:
                    data = _annotate(args.helper_url, raw, hint, args.name, timeout=args.timeout)
                    rows.append({
                        "image": image.slug,
                        "variant": variant_name,
                        "hint": hint,
                        "ok": True,
                        "suggested_label": data.get("suggested_label"),
                        "suggested_name": data.get("suggested_name"),
                        "confidence": data.get("confidence"),
                        "style_tags": data.get("style_tags") or [],
                        "colors": data.get("colors") or [],
                        "raw": data,
                    })
                except Exception as exc:
                    rows.append({
                        "image": image.slug,
                        "variant": variant_name,
                        "hint": hint,
                        "ok": False,
                        "error": str(exc),
                    })

    _write_reports(out_dir, rows, source_files)
    print(f"Wrote {out_dir / 'report.html'}")
    print(f"Wrote {out_dir / 'summary.json'}")
    print(f"Wrote {out_dir / 'results.csv'}")
    return 0 if any(row.get("ok") for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
