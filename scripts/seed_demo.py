#!/usr/bin/env python3
"""Seed script v2 — 5 vibes, 10 complete outfits, all items from same outfits.

Strategy:
  - Pick 5 vibes from the dataset
  - Find 2 complete outfits per vibe = 10 outfits total
  - Take ALL clothing items from each outfit (top, pants/skirt/dress, feet, bag, etc.)
  - This ensures items within each outfit are coherent (same source image)
  - Embeddings are pre-computed FashionSigLIP vectors from test.pt

Usage:
    python scripts/seed_demo.py           # create users + seed wardrobe
    python scripts/upload_wardrobe_via_api.py  # push to Docker
"""
from __future__ import annotations

import json
import random
import sqlite3
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Optional

import httpx
import numpy as np
import torch
from PIL import Image, ImageOps

# ── Config ────────────────────────────────────────────────────────────────────
BASE_URL = "http://localhost:8000"
PROJECT_ROOT = Path(__file__).resolve().parents[1]

EMBEDDINGS_PATH = PROJECT_ROOT / "data/embeddings/fashionsiglip_item_regions_v1/test.pt"

AI_DB_PATH = PROJECT_ROOT / "services/ai-service/ai.db"
WARDROBE_UPLOADS_LOCAL = PROJECT_ROOT / "services/ai-service/data/wardrobe_uploads"

# 5 visually distinct, well-populated vibes
TARGET_VIBES = [
    "dark_academia",
    "streetwear",
    "old_money",
    "cottagecore",
    "balletcore",
]
OUTFITS_PER_VIBE = 2   # → 10 outfits total

# Labels we keep (no body parts)
KEEP_LABELS = {"top", "pants", "skirt", "dress", "feet", "bag", "hat", "belt", "glasses", "scarf", "jewelry", "shorts"}

FASHN_TO_WARDROBE = {
    "top": "top", "shirt": "top", "blouse": "top", "sweater": "top",
    "jacket": "top", "coat": "top", "blazer": "top", "hoodie": "top",
    "pants": "pants", "jeans": "pants", "trousers": "pants", "leggings": "pants",
    "shorts": "shorts", "skirt": "skirt",
    "dress": "dress", "jumpsuit": "dress",
    "feet": "feet", "shoes": "feet", "heels": "feet", "boots": "feet",
    "sneakers": "feet", "loafers": "feet", "sandals": "feet",
    "bag": "bag", "handbag": "bag", "backpack": "bag", "tote": "bag",
    "hat": "hat", "cap": "hat", "beanie": "hat",
    "belt": "belt", "glasses": "glasses", "sunglasses": "glasses",
    "scarf": "scarf", "jewelry": "jewelry", "necklace": "jewelry",
    "watch": "jewelry", "earrings": "jewelry",
}


def norm_label(raw: str) -> Optional[str]:
    return FASHN_TO_WARDROBE.get(raw.lower().strip())


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def register(client: httpx.Client, username: str, email: str, password: str) -> dict:
    r = client.post(f"{BASE_URL}/auth/register", json={
        "username": username, "email": email, "password": password,
    }, timeout=15)
    if r.status_code not in (200, 201):
        return {}
    return r.json()


def login(client: httpx.Client, email: str, password: str) -> str:
    r = client.post(f"{BASE_URL}/auth/login", json={"email": email, "password": password}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


def get_user_id(client: httpx.Client, token: str) -> Optional[str]:
    r = client.get(f"{BASE_URL}/auth/me", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if r.status_code == 200:
        return r.json().get("id")
    return None


# ── Image helpers ─────────────────────────────────────────────────────────────

def pick_bg(pil: Image.Image) -> tuple:
    small = pil.copy()
    small.thumbnail((64, 64))
    avg = np.array(small).reshape(-1, 3).mean()
    return (255, 255, 255) if avg < 80 else (0, 0, 0)


def make_display(pil: Image.Image, size: int = 512) -> Image.Image:
    bg = pick_bg(pil)
    img = pil.copy()
    img.thumbnail((size - 40, size - 40), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (size, size), bg)
    x = (size - img.width) // 2
    y = (size - img.height) // 2
    canvas.paste(img, (x, y))
    return canvas


def dominant_colors(pil: Image.Image, n: int = 3) -> list[str]:
    small = pil.copy()
    small = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT).convert("RGB")
    pixels = np.array(small).reshape(-1, 3)
    unique, counts = np.unique(pixels, axis=0, return_counts=True)
    idx = np.argsort(-counts)[:n]
    return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in unique[idx]]


# ── Core: select outfits ──────────────────────────────────────────────────────

def select_outfits(n_vibes: int = 5, per_vibe: int = 2) -> list[list[dict]]:
    """
    Returns a list of outfits. Each outfit is a list of item dicts:
    {label, raw_label, vibe, outfit_key, region_image_path, pixel_ratio, embedding}

    Items within an outfit come from the SAME source image → coherent style.
    """
    print(f"\nLoading embeddings from {EMBEDDINGS_PATH}...")
    data = torch.load(str(EMBEDDINGS_PATH), map_location="cpu", weights_only=False)
    rows = data["item_rows"]
    all_embs: torch.Tensor = data["item_embeddings"]

    # Group indices by (vibe, outfit_key)
    # outfit_key = parent dir of region_image_path (e.g. outfits/dark_academia/abc123)
    outfits_by_vibe: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))

    for idx, row in enumerate(rows):
        vibe = row["vibe"]
        if vibe not in TARGET_VIBES:
            continue
        label = norm_label(row.get("label", ""))
        if label is None:
            continue
        path = Path(row["region_image_path"])
        if not path.exists():
            continue
        # outfit_key = grandparent dir name (unique per source outfit)
        outfit_key = path.parent.parent.name  # e.g. "abc123-def456"
        outfits_by_vibe[vibe][outfit_key].append(idx)

    # Filter: keep outfits with at least 2 clothing items
    good_outfits: dict[str, list[str]] = {}
    for vibe in TARGET_VIBES:
        keys = [k for k, idxs in outfits_by_vibe[vibe].items() if len(idxs) >= 2]
        good_outfits[vibe] = keys

    missing = [v for v in TARGET_VIBES if len(good_outfits.get(v, [])) < per_vibe]
    if missing:
        print(f"  WARNING: vibes with fewer than {per_vibe} good outfits: {missing}")

    rng = random.Random(42)
    selected_outfits: list[list[dict]] = []

    for vibe in TARGET_VIBES:
        candidates = good_outfits.get(vibe, [])
        rng.shuffle(candidates)
        picked = 0
        for outfit_key in candidates:
            if picked >= per_vibe:
                break
            idxs = outfits_by_vibe[vibe][outfit_key]
            items = []
            for idx in idxs:
                row = rows[idx]
                label = norm_label(row.get("label", ""))
                if label is None:
                    continue
                items.append({
                    "label": label,
                    "raw_label": row.get("label", "top"),
                    "vibe": vibe,
                    "outfit_key": outfit_key,
                    "region_image_path": row["region_image_path"],
                    "pixel_ratio": row.get("pixel_ratio", 0.0),
                    "embedding": all_embs[idx].numpy(),
                })
            selected_outfits.append(items)
            print(f"  [{vibe}] outfit {picked+1}: {len(items)} items → {[i['label'] for i in items]}")
            picked += 1

    total_items = sum(len(o) for o in selected_outfits)
    print(f"\nSelected {len(selected_outfits)} outfits, {total_items} items total")
    return selected_outfits


# ── DB helper ─────────────────────────────────────────────────────────────────

def wipe_wardrobe(user_id: str) -> None:
    if not AI_DB_PATH.exists():
        return
    conn = sqlite3.connect(AI_DB_PATH)
    n = conn.execute("DELETE FROM wardrobe_items WHERE user_id=?", (user_id,)).rowcount
    conn.commit()
    conn.close()
    print(f"  Wiped {n} existing items for {user_id}")


def insert_item(user_id: str, item_id: str, label: str, name: str,
                image_url: str, thumbnail_url: str, emb: np.ndarray,
                colors: list[str], style_tags: list[str], pixel_ratio: float) -> None:
    conn = sqlite3.connect(AI_DB_PATH)
    conn.execute(
        """INSERT OR REPLACE INTO wardrobe_items
           (id, user_id, label, name, image_url, thumbnail_url,
            embedding_blob, embedding_dim, dominant_colors, style_tags,
            pixel_ratio, source, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
        (item_id, user_id, label, name, image_url, thumbnail_url,
         emb.astype(np.float32).tobytes(), len(emb),
         json.dumps(colors), json.dumps(style_tags),
         float(pixel_ratio), "segmented"),
    )
    conn.commit()
    conn.close()


# ── Seed wardrobe ─────────────────────────────────────────────────────────────

def seed_wardrobe(user_id: str) -> None:
    wipe_wardrobe(user_id)
    outfits = select_outfits(n_vibes=len(TARGET_VIBES), per_vibe=OUTFITS_PER_VIBE)

    uploads_dir = WARDROBE_UPLOADS_LOCAL / user_id
    uploads_dir.mkdir(parents=True, exist_ok=True)

    seeded = 0
    for outfit_idx, outfit_items in enumerate(outfits):
        vibe = outfit_items[0]["vibe"]
        print(f"\n  Outfit {outfit_idx+1} [{vibe}]:")
        for item_data in outfit_items:
            item_id = str(uuid.uuid4())
            src = Path(item_data["region_image_path"])
            try:
                pil = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
            except Exception as e:
                print(f"    SKIP {src.name}: {e}")
                continue

            display = make_display(pil)
            img_path = uploads_dir / f"{item_id}.jpg"
            thumb_path = uploads_dir / f"{item_id}_thumb.jpg"
            display.save(str(img_path), "JPEG", quality=90)
            thumb = display.copy()
            thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
            thumb.save(str(thumb_path), "JPEG", quality=85)

            label = item_data["label"]
            raw = item_data["raw_label"]
            name = f"{raw.title()} ({vibe.replace('_', ' ').title()})"

            insert_item(
                user_id=user_id,
                item_id=item_id,
                label=label,
                name=name,
                image_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}.jpg",
                thumbnail_url=f"/ai/wardrobe-uploads/{user_id}/{item_id}_thumb.jpg",
                emb=item_data["embedding"],
                colors=dominant_colors(pil),
                style_tags=[vibe],
                pixel_ratio=item_data["pixel_ratio"],
            )
            seeded += 1
            print(f"    [{seeded:2d}] [{label:8}] {name[:55]}")

    total = sqlite3.connect(AI_DB_PATH).execute("SELECT COUNT(*) FROM wardrobe_items").fetchone()[0]
    print(f"\nSeeded {seeded} items. Total in local DB: {total}")


# ── Users ─────────────────────────────────────────────────────────────────────

USERS = [
    {"username": "ishak_demo",  "email": "ishak@example.com",  "password": "Demo1234!", "wardrobe": True},
    {"username": "sarah_vibe",  "email": "sarah@example.com",  "password": "Demo1234!", "wardrobe": False},
    {"username": "alex_style",  "email": "alex@example.com",   "password": "Demo1234!", "wardrobe": False},
]


def seed_users(client: httpx.Client) -> dict[str, str]:
    tokens: dict[str, str] = {}
    for u in USERS:
        print(f"\n  Registering {u['username']}...")
        register(client, u["username"], u["email"], u["password"])
        try:
            token = login(client, u["email"], u["password"])
            tokens[u["username"]] = token
            print(f"    OK — token: {token[:20]}...")
        except Exception as e:
            print(f"    FAIL: {e}")
    return tokens


def main() -> None:
    print("=" * 60)
    print("Vibe App — Demo Seed Script v2")
    print(f"Strategy: {len(TARGET_VIBES)} vibes x {OUTFITS_PER_VIBE} outfits = {len(TARGET_VIBES)*OUTFITS_PER_VIBE} outfits")
    print("=" * 60)

    try:
        r = httpx.get(f"{BASE_URL}/health", timeout=5)
        print(f"Gateway: {r.text[:60]}")
    except Exception as e:
        print(f"Gateway not reachable: {e}")
        sys.exit(1)

    client = httpx.Client()

    print("\n-- Step 1: Users --")
    tokens = seed_users(client)

    print("\n-- Step 2: User IDs --")
    user_ids: dict[str, str] = {}
    for username, token in tokens.items():
        uid = get_user_id(client, token)
        if uid:
            user_ids[username] = uid
            print(f"  {username}: {uid}")

    print("\n-- Step 3: Wardrobe --")
    if "ishak_demo" in user_ids:
        seed_wardrobe(user_ids["ishak_demo"])
    else:
        print("ishak_demo not found, skipping wardrobe")

    print("\n" + "=" * 60)
    print("Done! Credentials:")
    for u in USERS:
        uid = user_ids.get(u["username"], "N/A")
        tag = " <- wardrobe" if u["wardrobe"] else ""
        print(f"  {u['username']}{tag}  {u['email']} / {u['password']}  [{uid}]")


if __name__ == "__main__":
    main()
