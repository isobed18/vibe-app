#!/usr/bin/env python3
"""Seed script — creates 3 test users and populates one wardrobe with real masked items.

Usage (run from WardrobeAware root):
    python scripts/seed_demo.py

Requirements:
    - Gateway must be running on http://localhost:8000
    - AI service must be running (wardrobe endpoint)
    - fashionsiglip_item_regions_v1 embeddings must exist at data/embeddings/

What it does:
    1. Wipes existing users + AI wardrobe DB entries (clean slate)
    2. Creates 3 users:
        - ishak_demo   (wardrobe user — gets real masked item dataset)
        - sarah_vibe   (regular user)
        - alex_style   (regular user)
    3. For ishak_demo: loads 30 masked item crop images from
       data/processed/fashn_item_regions_v1/ + pre-computed FashionSigLIP embeddings
       from data/embeddings/fashionsiglip_item_regions_v1/test.pt and inserts them
       directly into the AI DB (bypasses upload → no model loading needed at seed time).
    4. Prints tokens for all 3 users.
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
PROCESSED_DIR = PROJECT_ROOT / "data/processed/fashn_item_regions_v1/outfits"

# AI service wardrobe uploads — inside Docker this is a named volume, locally it's here
AI_DB_PATH = PROJECT_ROOT / "services/ai-service/ai.db"
WARDROBE_UPLOADS_LOCAL = PROJECT_ROOT / "services/ai-service/data/wardrobe_uploads"

# How many wardrobe items to seed per wardrobe user
WARDROBE_ITEMS_TARGET = 30
# Which vibes to pull items from (diverse, visually interesting)
TARGET_VIBES = [
    "old_money", "streetwear", "dark_academia", "cottagecore",
    "minimalist", "balletcore", "gorpcore", "coquette", "preppy",
    "biker", "bohemian", "athleisure",
]
# Label priority for a complete outfit coverage
LABEL_SLOTS = ["top", "pants", "dress", "skirt", "feet", "bag", "hat", "belt", "glasses", "scarf", "jewelry"]

# ── Label normalisation ──────────────────────────────────────────────────────
FASHN_TO_WARDROBE = {
    "top": "top",
    "shirt": "top",
    "blouse": "top",
    "sweater": "top",
    "jacket": "top",     # jacket → wardrobe label "top" for now (no jacket slot)
    "coat": "top",
    "blazer": "top",
    "hoodie": "top",
    "pants": "pants",
    "jeans": "pants",
    "trousers": "pants",
    "leggings": "pants",
    "shorts": "shorts",
    "skirt": "skirt",
    "dress": "dress",
    "jumpsuit": "dress",
    "feet": "feet",
    "shoes": "feet",
    "heels": "feet",
    "boots": "feet",
    "sneakers": "feet",
    "loafers": "feet",
    "sandals": "feet",
    "bag": "bag",
    "handbag": "bag",
    "backpack": "bag",
    "tote": "bag",
    "hat": "hat",
    "cap": "hat",
    "beanie": "hat",
    "belt": "belt",
    "glasses": "glasses",
    "sunglasses": "glasses",
    "scarf": "scarf",
    "jewelry": "jewelry",
    "necklace": "jewelry",
    "earrings": "jewelry",
    "bracelet": "jewelry",
    "watch": "jewelry",
}
VALID_LABELS = set(FASHN_TO_WARDROBE.values())


def normalise_label(raw: str) -> Optional[str]:
    raw = raw.lower().strip()
    return FASHN_TO_WARDROBE.get(raw)


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def register(client: httpx.Client, username: str, email: str, password: str) -> dict:
    r = client.post(f"{BASE_URL}/auth/register", json={
        "username": username, "email": email, "password": password,
    }, timeout=15)
    if r.status_code not in (200, 201):
        print(f"  ⚠️  register {username}: {r.status_code} {r.text[:120]}")
        return {}
    return r.json()


def login(client: httpx.Client, email: str, password: str) -> str:
    r = client.post(f"{BASE_URL}/auth/login", json={"email": email, "password": password}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


# ── Embedding helpers ─────────────────────────────────────────────────────────

def embedding_to_bytes(emb: np.ndarray) -> bytes:
    return emb.astype(np.float32).tobytes()


def extract_dominant_colors(pil_image: Image.Image, n: int = 3) -> list[str]:
    small = pil_image.copy()
    small = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT).convert("RGB")
    pixels = np.array(small).reshape(-1, 3)
    unique, counts = np.unique(pixels, axis=0, return_counts=True)
    sorted_idx = np.argsort(-counts)[:n]
    return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in unique[sorted_idx]]


def pick_bg_color(pil_image: Image.Image) -> tuple[int, int, int]:
    small = pil_image.copy()
    small.thumbnail((64, 64))
    avg = np.array(small).reshape(-1, 3).mean()
    return (255, 255, 255) if avg < 80 else (0, 0, 0)


def make_display_image(pil_image: Image.Image, bg: tuple[int, int, int], size: int = 512) -> Image.Image:
    img = pil_image.copy()
    img.thumbnail((size - 40, size - 40), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (size, size), bg)
    x = (size - img.width) // 2
    y = (size - img.height) // 2
    canvas.paste(img, (x, y))
    return canvas


# ── DB helper ─────────────────────────────────────────────────────────────────

def wipe_wardrobe_db(user_id: str) -> None:
    """Delete all wardrobe items for user from the local SQLite."""
    db = AI_DB_PATH
    if not db.exists():
        print(f"  ℹ️  AI DB not found at {db}, skipping wipe")
        return
    conn = sqlite3.connect(db)
    deleted = conn.execute("DELETE FROM wardrobe_items WHERE user_id=?", (user_id,)).rowcount
    conn.commit()
    conn.close()
    print(f"  🗑️  Wiped {deleted} existing wardrobe items for {user_id}")


def insert_wardrobe_item(
    user_id: str,
    item_id: str,
    label: str,
    name: str,
    image_url: str,
    thumbnail_url: str,
    embedding: np.ndarray,
    dominant_colors: list[str],
    style_tags: list[str],
    pixel_ratio: float,
) -> None:
    db = AI_DB_PATH
    conn = sqlite3.connect(db)
    conn.execute(
        """INSERT OR REPLACE INTO wardrobe_items
           (id, user_id, label, name, image_url, thumbnail_url,
            embedding_blob, embedding_dim, dominant_colors, style_tags,
            pixel_ratio, source, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
        (
            item_id, user_id, label, name, image_url, thumbnail_url,
            embedding_to_bytes(embedding), len(embedding),
            json.dumps(dominant_colors), json.dumps(style_tags),
            pixel_ratio, "segmented",
        ),
    )
    conn.commit()
    conn.close()


# ── Main ──────────────────────────────────────────────────────────────────────

USERS = [
    {"username": "ishak_demo",  "email": "ishak@example.com",  "password": "Demo1234!", "wardrobe": True},
    {"username": "sarah_vibe",  "email": "sarah@example.com",  "password": "Demo1234!", "wardrobe": False},
    {"username": "alex_style",  "email": "alex@example.com",   "password": "Demo1234!", "wardrobe": False},
]


def seed_users(client: httpx.Client) -> dict[str, str]:
    """Register all users, return {username: token}."""
    tokens: dict[str, str] = {}
    for u in USERS:
        print(f"\n  👤 Registering {u['username']} ({u['email']})…")
        res = register(client, u["username"], u["email"], u["password"])
        if not res:
            # Try login if already exists
            try:
                token = login(client, u["email"], u["password"])
                print(f"     Already exists — logged in, token starts: {token[:16]}…")
                tokens[u["username"]] = token
                continue
            except Exception as e:
                print(f"     ❌ Could not login either: {e}")
                continue
        token = login(client, u["email"], u["password"])
        print(f"     ✅ Token: {token[:16]}…")
        tokens[u["username"]] = token
    return tokens


def select_items_from_embeddings(n: int = 30) -> list[dict]:
    """Select n diverse items from the item_regions_v1 test split."""
    print(f"\n📦 Loading FashionSigLIP item embeddings from {EMBEDDINGS_PATH}…")
    data = torch.load(str(EMBEDDINGS_PATH), map_location="cpu", weights_only=False)
    rows = data["item_rows"]
    all_embeddings: torch.Tensor = data["item_embeddings"]

    # Filter to target vibes + only items whose region image exists
    by_vibe_label: dict[tuple[str, str], list[int]] = defaultdict(list)
    for idx, row in enumerate(rows):
        vibe = row["vibe"]
        raw_label = row.get("label", "")
        label = normalise_label(raw_label)
        if label is None:
            continue
        if not Path(row["region_image_path"]).exists():
            continue
        by_vibe_label[(vibe, label)].append(idx)

    # Pick items: prioritise diverse labels across target vibes
    selected_indices: list[int] = []
    seen_vibes: dict[str, int] = defaultdict(int)
    rng = random.Random(42)

    # First pass: one item per (vibe, label) for target vibes
    for label in LABEL_SLOTS:
        for vibe in rng.sample(TARGET_VIBES, len(TARGET_VIBES)):
            key = (vibe, label)
            candidates = by_vibe_label.get(key, [])
            if candidates:
                chosen = rng.choice(candidates)
                if chosen not in selected_indices:
                    selected_indices.append(chosen)
                    seen_vibes[vibe] += 1
                if len(selected_indices) >= n:
                    break
        if len(selected_indices) >= n:
            break

    # Second pass: fill remaining from any target vibe
    if len(selected_indices) < n:
        all_candidates = []
        for vibe in TARGET_VIBES:
            for label in LABEL_SLOTS:
                all_candidates.extend(by_vibe_label.get((vibe, label), []))
        rng.shuffle(all_candidates)
        for idx in all_candidates:
            if idx not in selected_indices:
                selected_indices.append(idx)
            if len(selected_indices) >= n:
                break

    print(f"   Selected {len(selected_indices)} items from {len(set(rows[i]['vibe'] for i in selected_indices))} vibes")

    # Build result list
    selected: list[dict] = []
    for idx in selected_indices[:n]:
        row = rows[idx]
        emb = all_embeddings[idx].numpy()  # (768,)
        raw_label = row.get("label", "top")
        label = normalise_label(raw_label) or "top"
        selected.append({
            "idx": idx,
            "label": label,
            "raw_label": raw_label,
            "vibe": row["vibe"],
            "region_image_path": row["region_image_path"],
            "pixel_ratio": row.get("pixel_ratio", 0.0),
            "embedding": emb,
        })

    return selected


def seed_wardrobe(user_id: str) -> None:
    """Seed wardrobe items for the given user_id directly into the AI DB."""
    wipe_wardrobe_db(user_id)

    items = select_items_from_embeddings(WARDROBE_ITEMS_TARGET)

    # Prepare uploads dir
    uploads_dir = WARDROBE_UPLOADS_LOCAL / user_id
    uploads_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n🎨 Seeding {len(items)} wardrobe items for user {user_id}…")
    seeded = 0
    for item_data in items:
        item_id = str(uuid.uuid4())
        src_path = Path(item_data["region_image_path"])

        try:
            pil = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
        except Exception as e:
            print(f"   ⚠️  Could not open {src_path}: {e}")
            continue

        # Clean background display image (black/white, NO Gaussian noise)
        bg = pick_bg_color(pil)
        display = make_display_image(pil, bg, size=512)

        # Save display image and thumbnail
        img_path = uploads_dir / f"{item_id}.jpg"
        thumb_path = uploads_dir / f"{item_id}_thumb.jpg"
        display.save(str(img_path), "JPEG", quality=90)
        thumb = display.copy()
        thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
        thumb.save(str(thumb_path), "JPEG", quality=85)

        dominant_colors = extract_dominant_colors(pil)
        label = item_data["label"]
        vibe = item_data["vibe"]
        raw_label = item_data["raw_label"]
        name = f"{raw_label.title()} ({vibe.replace('_', ' ').title()})"

        image_url = f"/ai/wardrobe-uploads/{user_id}/{item_id}.jpg"
        thumbnail_url = f"/ai/wardrobe-uploads/{user_id}/{item_id}_thumb.jpg"

        insert_wardrobe_item(
            user_id=user_id,
            item_id=item_id,
            label=label,
            name=name,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            embedding=item_data["embedding"],
            dominant_colors=dominant_colors,
            style_tags=[vibe],
            pixel_ratio=item_data["pixel_ratio"],
        )
        seeded += 1
        print(f"   ✅ {seeded:2d}/{len(items)}: [{label:8}] {name[:55]}")

    print(f"\n✅ Seeded {seeded} wardrobe items")


def get_user_id_from_token(client: httpx.Client, token: str) -> Optional[str]:
    r = client.get(f"{BASE_URL}/auth/me", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if r.status_code == 200:
        return r.json().get("id")
    return None


def main() -> None:
    print("=" * 60)
    print("🌱 Vibe App — Demo Seed Script")
    print("=" * 60)

    # Check gateway
    try:
        r = httpx.get(f"{BASE_URL}/health", timeout=5)
        print(f"✅ Gateway reachable — status: {r.text[:60]}")
    except Exception as e:
        print(f"❌ Gateway not reachable at {BASE_URL}: {e}")
        sys.exit(1)

    client = httpx.Client()

    # Step 1: Create users
    print("\n── Step 1: Creating users ──────────────────────────────")
    tokens = seed_users(client)

    if not tokens:
        print("❌ No users created. Aborting.")
        sys.exit(1)

    # Step 2: Get user IDs
    print("\n── Step 2: Resolving user IDs ──────────────────────────")
    user_ids: dict[str, str] = {}
    for username, token in tokens.items():
        uid = get_user_id_from_token(client, token)
        if uid:
            user_ids[username] = uid
            print(f"  {username}: {uid}")

    # Step 3: Seed wardrobe for ishak_demo
    wardrobe_username = "ishak_demo"
    if wardrobe_username in user_ids:
        print(f"\n── Step 3: Seeding wardrobe for {wardrobe_username} ───────────")
        seed_wardrobe(user_ids[wardrobe_username])
    else:
        print(f"\n⚠️  {wardrobe_username} not registered, skipping wardrobe seed")

    # Step 4: Print summary
    print("\n" + "=" * 60)
    print("🎉 Done! User credentials:")
    print("=" * 60)
    for u in USERS:
        username = u["username"]
        token = tokens.get(username, "N/A")
        uid = user_ids.get(username, "N/A")
        wardrobe_tag = " ← wardrobe user" if u["wardrobe"] else ""
        print(f"\n  👤 {username}{wardrobe_tag}")
        print(f"     email   : {u['email']}")
        print(f"     password: {u['password']}")
        print(f"     user_id : {uid}")
        print(f"     token   : {token[:32]}…" if len(token) > 32 else f"     token   : {token}")

    print(f"\n  AI DB  : {AI_DB_PATH}")
    print(f"  Uploads: {WARDROBE_UPLOADS_LOCAL}")


if __name__ == "__main__":
    main()
