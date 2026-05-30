"""
Seed a user's wardrobe with real Polyvore items — for testing the Outfit
Transformer (compatibility / recommendations) on actual catalog items.

It mints a short-lived JWT for the target user (services share SECRET_KEY), then
calls the existing /ai/wardrobe/items/seed endpoint with gender-appropriate
Polyvore items (one or more per slot) so the OT recommender has a real wardrobe
to assemble outfits from.

Usage (host, with the stack up):
    python scripts/seed_polyvore_wardrobe.py --username ishak --gender male --per-slot 2
    python scripts/seed_polyvore_wardrobe.py --user-id <id> --gender female

Requires: the Polyvore dataset at --polyvore-dir (images + metadata + categories).
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from jose import jwt

GATEWAY = os.getenv("GATEWAY_URL", "http://localhost:8000")
USER_SVC = os.getenv("USER_SERVICE_URL", "http://localhost:8001")
SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars-min")

# Polyvore main_category → wardrobe label (must be in ai-service VALID_LABELS and
# map cleanly through the OT engine's normalize_category).
SLOT_TO_LABEL = {
    "tops": "top", "bottoms": "pants", "shoes": "feet", "outerwear": "jacket",
    "bags": "bag", "all-body": "dress", "hats": "hat", "sunglasses": "glasses",
    "scarves": "scarf", "jewellery": "jewelry",
}
# Slots we want a wearable test outfit to span.
WANTED_SLOTS = ["tops", "bottoms", "all-body", "shoes", "outerwear", "bags"]


ROOT = Path(__file__).resolve().parents[1]


def default_polyvore_dir() -> Path:
    return Path(os.getenv("POLYVORE_DIR") or ROOT / "data" / "polyvore_outfits")


def load_categories(polyvore_dir: Path) -> dict:
    out = {}
    with open(polyvore_dir / "categories.csv", encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) < 3 or row[0].strip().lower() == "category_id":
                continue
            cid, sub, main = row[0].strip(), row[1].strip(), row[2].strip().lower()
            out[cid] = {"sub": sub, "main": main,
                        "gender": "male" if sub.lower().startswith("male") else "female"}
    return out


def resolve_user_id(username: str | None, user_id: str | None) -> str:
    if user_id:
        return user_id
    # Mint an admin-ish internal token isn't needed; query the internal endpoint
    # isn't username-keyed, so ask the operator to pass --user-id if lookup fails.
    raise SystemExit("Pass --user-id (username lookup not exposed). "
                     "Find it via: docker exec wardrobeaware-user-service-1 ...")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--username")
    ap.add_argument("--user-id", required=True, help="target user's id")
    ap.add_argument("--gender", choices=["male", "female"], default="male")
    ap.add_argument("--per-slot", type=int, default=2)
    ap.add_argument("--polyvore-dir", default=str(default_polyvore_dir()))
    ap.add_argument("--clear", action="store_true", help="clear existing wardrobe first")
    args = ap.parse_args()

    polyvore_dir = Path(args.polyvore_dir)
    images_dir = polyvore_dir / "images"
    cats = load_categories(polyvore_dir)
    meta = json.load(open(polyvore_dir / "polyvore_item_metadata.json", encoding="utf-8"))

    # Bucket candidate item_ids by slot for the chosen gender.
    by_slot: dict[str, list[str]] = {s: [] for s in WANTED_SLOTS}
    for item_id, info in meta.items():
        cat = cats.get(str(info.get("category_id")))
        if not cat or cat["gender"] != args.gender:
            continue
        if cat["main"] in by_slot and (images_dir / f"{item_id}.jpg").exists():
            by_slot[cat["main"]].append(str(item_id))

    # Pick items per slot.
    chosen = []
    for slot, ids in by_slot.items():
        random.shuffle(ids)
        for item_id in ids[: args.per_slot]:
            img = images_dir / f"{item_id}.jpg"
            chosen.append({
                "label": SLOT_TO_LABEL[slot],
                "name": f"Polyvore {slot} {item_id}",
                "image_b64": base64.b64encode(img.read_bytes()).decode(),
                "embedding_b64": "",          # OT reads images; no embedding needed
                "dominant_colors": [],
                "style_tags": ["polyvore", args.gender],
            })
    if not chosen:
        raise SystemExit("No Polyvore items matched — check --polyvore-dir / --gender.")

    token = jwt.encode(
        {"sub": args.user_id, "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        SECRET_KEY, algorithm="HS256",
    )
    resp = httpx.post(
        f"{GATEWAY}/ai/wardrobe/items/seed",
        headers={"Authorization": f"Bearer {token}"},
        json={"items": chosen, "clear_existing": args.clear},
        timeout=120.0,
    )
    print("seed status:", resp.status_code, resp.text[:300])
    if resp.status_code == 200:
        print(f"Seeded {len(chosen)} {args.gender} Polyvore items into wardrobe of {args.user_id}.")


if __name__ == "__main__":
    main()
