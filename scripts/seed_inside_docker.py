"""
Minimal seed script that runs INSIDE the Docker container.
Writes wardrobe items into /data/ai.db using the pre-computed embeddings
mounted from the host at /data/raw (ai-service mounts ./data/raw:/data/raw).

Items are written using numpy arrays converted from the .pt file.

Usage (from project root):
    docker cp scripts/seed_inside_docker.py wardrobeaware-ai-service-1:/tmp/
    docker exec wardrobeaware-ai-service-1 python3 /tmp/seed_inside_docker.py
"""
from __future__ import annotations

import json
import random
import sqlite3
import uuid
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
import torch

DB_PATH = "/data/ai.db"
EMBEDDINGS_PATH = Path("/data/raw").parent / "embeddings/fashionsiglip_item_regions_v1/test.pt"
# Fallback paths — try common locations
EMBEDDING_PATHS_TO_TRY = [
    Path("/data/embeddings/fashionsiglip_item_regions_v1/test.pt"),
    Path("/data/raw/../embeddings/fashionsiglip_item_regions_v1/test.pt"),
    # If host dir is mounted somewhere else
    Path("/workspace/data/embeddings/fashionsiglip_item_regions_v1/test.pt"),
]
UPLOADS_DIR = Path("/app/data/wardrobe_uploads")

# The wardrobe user (created by seed_demo.py via API)
WARDROBE_USER_EMAIL = "ishak@example.com"
WARDROBE_ITEMS_N = 30

TARGET_VIBES = [
    "old_money", "streetwear", "dark_academia", "cottagecore",
    "minimalist", "balletcore", "gorpcore", "coquette", "preppy",
    "biker", "bohemian", "athleisure",
]
LABEL_SLOTS = ["top", "pants", "dress", "skirt", "feet", "bag", "hat", "belt", "glasses", "scarf"]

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
    "scarf": "scarf",
    "jewelry": "jewelry", "necklace": "jewelry", "watch": "jewelry",
}


def find_embedding_file():
    for p in EMBEDDING_PATHS_TO_TRY:
        p = p.resolve()
        if p.exists():
            return p
    # Search
    for root in [Path("/data"), Path("/app"), Path("/workspace")]:
        found = list(root.rglob("fashionsiglip_item_regions_v1/test.pt"))
        if found:
            return found[0]
    return None


def get_user_id(email: str):
    # Look in user service DB — but that's a different service
    # We stored it in the AI DB after calling the API; we need another approach
    # Just read from ai.db any user that has items, or look at the passed user_id
    # Actually: seed_demo.py wrote to LOCAL ai.db. We need to find the user_id via API.
    # For now, query user.db via docker exec or use known ID from seed output.
    # Return None and let caller handle.
    return None


def embedding_to_bytes(emb: np.ndarray) -> bytes:
    return emb.astype(np.float32).tobytes()


def pick_bg_color(pil_image: Image.Image) -> tuple:
    small = pil_image.copy()
    small.thumbnail((64, 64))
    avg = np.array(small).reshape(-1, 3).mean()
    return (255, 255, 255) if avg < 80 else (0, 0, 0)


def make_display_image(pil_image: Image.Image, bg: tuple, size: int = 512) -> Image.Image:
    img = pil_image.copy()
    img.thumbnail((size - 40, size - 40), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (size, size), bg)
    x = (size - img.width) // 2
    y = (size - img.height) // 2
    canvas.paste(img, (x, y))
    return canvas


def extract_dominant_colors(pil_image: Image.Image, n: int = 3) -> list:
    small = pil_image.copy()
    small = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT).convert("RGB")
    pixels = np.array(small).reshape(-1, 3)
    unique, counts = np.unique(pixels, axis=0, return_counts=True)
    sorted_idx = np.argsort(-counts)[:n]
    return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in unique[sorted_idx]]


def ensure_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS wardrobe_items (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            label TEXT NOT NULL,
            name TEXT,
            image_url TEXT NOT NULL,
            thumbnail_url TEXT,
            embedding_blob BLOB,
            embedding_dim INTEGER DEFAULT 768,
            dominant_colors TEXT,
            style_tags TEXT,
            pixel_ratio REAL,
            source TEXT DEFAULT 'upload',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


def main(user_id: str):
    print(f"Seeding wardrobe for user_id={user_id}")

    emb_path = find_embedding_file()
    if emb_path is None:
        print("ERROR: Could not find embedding file. Mount the data directory.")
        return

    print(f"Loading embeddings from {emb_path}...")
    data = torch.load(str(emb_path), map_location="cpu", weights_only=False)
    rows = data["item_rows"]
    all_embs = data["item_embeddings"]

    # Select items
    by_vibe_label = defaultdict(list)
    for idx, row in enumerate(rows):
        label = FASHN_TO_WARDROBE.get(row.get("label", "").lower())
        if not label:
            continue
        path = Path(row["region_image_path"])
        if not path.exists():
            # Try mapping from host path to container — the processed dir won't be mounted
            # We'll skip missing files
            continue
        by_vibe_label[(row["vibe"], label)].append(idx)

    selected = []
    rng = random.Random(42)
    for label in LABEL_SLOTS:
        for vibe in rng.sample(TARGET_VIBES, len(TARGET_VIBES)):
            candidates = by_vibe_label.get((vibe, label), [])
            if candidates:
                chosen = rng.choice(candidates)
                if chosen not in selected:
                    selected.append(chosen)
            if len(selected) >= WARDROBE_ITEMS_N:
                break
        if len(selected) >= WARDROBE_ITEMS_N:
            break

    print(f"Selected {len(selected)} items")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    user_uploads = UPLOADS_DIR / user_id
    user_uploads.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    ensure_table(conn)

    # Clear existing items for this user
    deleted = conn.execute("DELETE FROM wardrobe_items WHERE user_id=?", (user_id,)).rowcount
    conn.commit()
    if deleted:
        print(f"Cleared {deleted} existing items")

    seeded = 0
    for idx in selected[:WARDROBE_ITEMS_N]:
        row = rows[idx]
        emb = all_embs[idx].numpy()
        raw_label = row.get("label", "top")
        label = FASHN_TO_WARDROBE.get(raw_label.lower(), "top")
        vibe = row["vibe"]
        src_path = Path(row["region_image_path"])

        try:
            pil = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
        except Exception as e:
            print(f"  SKIP {src_path.name}: {e}")
            continue

        bg = pick_bg_color(pil)
        display = make_display_image(pil, bg, 512)

        item_id = str(uuid.uuid4())
        img_path = user_uploads / f"{item_id}.jpg"
        thumb_path = user_uploads / f"{item_id}_thumb.jpg"
        display.save(str(img_path), "JPEG", quality=90)
        thumb = display.copy()
        thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
        thumb.save(str(thumb_path), "JPEG", quality=85)

        dominant_colors = extract_dominant_colors(pil)
        name = f"{raw_label.title()} ({vibe.replace('_', ' ').title()})"
        image_url = f"/ai/wardrobe-uploads/{user_id}/{item_id}.jpg"
        thumbnail_url = f"/ai/wardrobe-uploads/{user_id}/{item_id}_thumb.jpg"

        conn.execute(
            "INSERT OR REPLACE INTO wardrobe_items "
            "(id, user_id, label, name, image_url, thumbnail_url, "
            "embedding_blob, embedding_dim, dominant_colors, style_tags, "
            "pixel_ratio, source, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))",
            (
                item_id, user_id, label, name, image_url, thumbnail_url,
                embedding_to_bytes(emb), len(emb),
                json.dumps(dominant_colors), json.dumps([vibe]),
                float(row.get("pixel_ratio", 0.0)), "segmented",
            ),
        )
        conn.commit()
        seeded += 1
        print(f"  [{seeded:2d}/{WARDROBE_ITEMS_N}] [{label:8}] {name[:55]}")

    conn.close()
    total = sqlite3.connect(DB_PATH).execute("SELECT COUNT(*) FROM wardrobe_items").fetchone()[0]
    print(f"\nDone! Seeded {seeded} items. Total in DB: {total}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python3 seed_inside_docker.py <user_id>")
        print("Get user_id from: python scripts/seed_demo.py (run on host first)")
        sys.exit(1)
    main(sys.argv[1])
