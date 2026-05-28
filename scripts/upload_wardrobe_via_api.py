"""
Upload wardrobe items to the running Docker AI service via the /items/seed bulk endpoint.
Reads locally seeded images + embeddings and POSTs them as JSON with base64 payloads.

This is the fast path — no FashionSigLIP needed inside Docker (embeddings pre-computed).

Usage:
    python scripts/upload_wardrobe_via_api.py
"""
from __future__ import annotations

import base64
import json
import sqlite3
import sys
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_AI_DB = PROJECT_ROOT / "services/ai-service/ai.db"
LOCAL_UPLOADS = PROJECT_ROOT / "services/ai-service/data/wardrobe_uploads"

GATEWAY = "http://localhost:8000"
WARDROBE_USER_EMAIL = "ishak@example.com"
WARDROBE_USER_PASSWORD = "Demo1234!"
BATCH_SIZE = 5  # items per request (keeps JSON size manageable)


def get_token() -> str:
    r = httpx.post(
        f"{GATEWAY}/auth/login",
        json={"email": WARDROBE_USER_EMAIL, "password": WARDROBE_USER_PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def get_user_id(token: str) -> str:
    r = httpx.get(f"{GATEWAY}/auth/me",
                  headers={"Authorization": f"Bearer {token}"}, timeout=10)
    r.raise_for_status()
    return r.json()["id"]


def read_local_wardrobe_items(user_id: str) -> list[dict]:
    conn = sqlite3.connect(LOCAL_AI_DB)
    rows = conn.execute(
        "SELECT id, label, name, image_url, embedding_blob, "
        "dominant_colors, style_tags, pixel_ratio, source "
        "FROM wardrobe_items WHERE user_id=?",
        (user_id,)
    ).fetchall()
    conn.close()
    return [
        {
            "id": r[0], "label": r[1], "name": r[2], "image_url": r[3],
            "embedding_blob": r[4], "dominant_colors": json.loads(r[5] or "[]"),
            "style_tags": json.loads(r[6] or "[]"), "pixel_ratio": r[7] or 0.0,
            "source": r[8] or "segmented",
        }
        for r in rows
    ]


def build_seed_payload(items: list[dict], user_id: str, clear: bool) -> dict:
    """Build JSON payload for /ai/wardrobe/items/seed."""
    seed_items = []
    for item in items:
        item_id = item["id"]
        img_path = LOCAL_UPLOADS / user_id / f"{item_id}.jpg"
        if not img_path.exists():
            print(f"  SKIP: image not found {img_path.name}")
            continue

        img_b64 = base64.b64encode(img_path.read_bytes()).decode()
        emb_blob = item["embedding_blob"]
        emb_hex = emb_blob.hex() if isinstance(emb_blob, bytes) else (emb_blob or "")

        seed_items.append({
            "label": item["label"],
            "name": item["name"],
            "image_b64": img_b64,
            "embedding_b64": emb_hex,
            "dominant_colors": item["dominant_colors"],
            "style_tags": item["style_tags"],
            "pixel_ratio": item["pixel_ratio"],
            "source": item["source"],
        })

    return {"items": seed_items, "clear_existing": clear}


def main() -> None:
    print("=" * 60)
    print("Wardrobe Seed API Upload")
    print("=" * 60)

    # Check gateway
    try:
        httpx.get(f"{GATEWAY}/health", timeout=5).raise_for_status()
        print(f"Gateway OK at {GATEWAY}")
    except Exception as e:
        print(f"ERROR: Gateway not reachable: {e}")
        sys.exit(1)

    # Login
    print(f"\nLogging in as {WARDROBE_USER_EMAIL}...")
    token = get_token()
    user_id = get_user_id(token)
    print(f"  user_id: {user_id}")

    # Read local items
    local_items = read_local_wardrobe_items(user_id)
    if not local_items:
        print("\nNo local wardrobe items found. Run scripts/seed_demo.py first.")
        sys.exit(1)
    print(f"\nFound {len(local_items)} items in local DB.")

    # Upload in batches
    total_inserted = 0
    for batch_start in range(0, len(local_items), BATCH_SIZE):
        batch = local_items[batch_start:batch_start + BATCH_SIZE]
        is_first = batch_start == 0
        payload = build_seed_payload(batch, user_id, clear=is_first)

        if not payload["items"]:
            continue

        names = [it["name"][:30] for it in payload["items"]]
        print(f"  Batch [{batch_start+1}–{batch_start+len(batch)}]: {names}")

        r = httpx.post(
            f"{GATEWAY}/ai/wardrobe/items/seed",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            content=json.dumps(payload).encode(),
            timeout=60,
        )
        if r.status_code in (200, 201):
            inserted = r.json().get("inserted", 0)
            total_inserted += inserted
            print(f"    Inserted: {inserted}")
        else:
            print(f"    ERROR {r.status_code}: {r.text[:200]}")

    print(f"\nTotal inserted: {total_inserted}")

    # Verify via GET
    r = httpx.get(f"{GATEWAY}/ai/wardrobe/items",
                  headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if r.status_code == 200:
        items = r.json().get("items", [])
        print(f"Wardrobe items visible via API: {len(items)}")
        for it in items[:6]:
            print(f"  [{it.get('label','?'):8}] {it.get('name','?')[:55]}")
    else:
        print(f"Could not verify: {r.status_code}")


if __name__ == "__main__":
    main()
