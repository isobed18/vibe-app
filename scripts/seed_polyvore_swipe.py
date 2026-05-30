"""
Build the Polyvore swipe deck.

Copies a sample of Polyvore item images into the ai-service's served directory
(services/ai-service/data/polyvore_swipe/<gender>/<slot>/) and then calls the
/swipe/seed-polyvore endpoint to register them as gender-tagged SwipeItems.

Usage (stack up):
    python scripts/seed_polyvore_swipe.py --per-slot 40
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SERVE_DIR = ROOT / "services" / "ai-service" / "data" / "polyvore_swipe"
GATEWAY = "http://localhost:8000"

SLOTS = ["tops", "bottoms", "shoes", "outerwear", "all-body", "bags"]


def default_polyvore_dir() -> Path:
    return Path(os.getenv("POLYVORE_DIR") or ROOT / "data" / "polyvore_outfits")


def load_categories(polyvore_dir: Path) -> dict:
    out = {}
    with open(polyvore_dir / "categories.csv", encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) < 3 or row[0].strip().lower() == "category_id":
                continue
            cid, sub, main = row[0].strip(), row[1].strip(), row[2].strip().lower()
            out[cid] = {"main": main, "sub": sub,
                        "gender": "male" if sub.lower().startswith("male") else "female"}
    return out


def _titlecase(s: str) -> str:
    s = (s or "").strip()
    return s[:1].upper() + s[1:] if s else s


def build_meta(info: dict, cat: dict) -> dict:
    """Human name + description from Polyvore metadata (fallbacks to url_name)."""
    title = (info.get("title") or "").strip()
    url_name = (info.get("url_name") or "").strip()
    desc = (info.get("description") or "").strip()
    name = _titlecase(title or url_name or cat["sub"]) or "Polyvore item"
    return {
        "name": name[:80],
        "description": (desc or _titlecase(url_name) or cat["sub"])[:300],
        "subcategory": cat["sub"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--polyvore-dir", default=str(default_polyvore_dir()))
    ap.add_argument("--per-slot", type=int, default=40, help="images per gender+slot")
    ap.add_argument("--clear", action="store_true", default=True)
    args = ap.parse_args()

    polyvore_dir = Path(args.polyvore_dir)
    images_dir = polyvore_dir / "images"
    cats = load_categories(polyvore_dir)
    meta = json.load(open(polyvore_dir / "polyvore_item_metadata.json", encoding="utf-8"))

    if SERVE_DIR.exists():
        shutil.rmtree(SERVE_DIR)
    SERVE_DIR.mkdir(parents=True, exist_ok=True)

    counts: dict = {}
    copied = 0
    manifest: dict = {}
    for item_id, info in meta.items():
        cat = cats.get(str(info.get("category_id")))
        if not cat or cat["main"] not in SLOTS:
            continue
        key = (cat["gender"], cat["main"])
        if counts.get(key, 0) >= args.per_slot:
            continue
        src = images_dir / f"{item_id}.jpg"
        if not src.exists():
            continue
        dst = SERVE_DIR / cat["gender"] / cat["main"] / f"{item_id}.jpg"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)
        rel = dst.relative_to(SERVE_DIR).as_posix()
        manifest[rel] = {**build_meta(info, cat), "category": cat["main"], "gender": cat["gender"]}
        counts[key] = counts.get(key, 0) + 1
        copied += 1

    # Sidecar manifest so the seed endpoint can attach names/descriptions.
    (SERVE_DIR / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    print(f"copied {copied} images into {SERVE_DIR} (+ manifest.json)")

    # Register them (dev endpoint, no auth).
    r = httpx.post(f"{GATEWAY}/swipe/seed-polyvore", params={"clear": "true"}, timeout=120)
    print("seed-polyvore:", r.status_code, r.text[:200])


if __name__ == "__main__":
    main()
