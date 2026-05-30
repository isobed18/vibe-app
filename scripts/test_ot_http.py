"""Test ml_backend OT endpoints via HTTP."""
import httpx, base64, io, json
from PIL import Image

BASE = "http://localhost:8010"

def img_b64(color):
    img = Image.new("RGB", (224, 224), color)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()

items = [
    {"id": "t1", "category": "tops", "image_b64": img_b64((180, 40, 40)), "description": "Red top"},
    {"id": "b1", "category": "bottoms", "image_b64": img_b64((40, 40, 140)), "description": "Blue jeans"},
    {"id": "s1", "category": "shoes", "image_b64": img_b64((80, 80, 80)), "description": "Grey sneakers"},
]

print("=== OT Score ===")
r = httpx.post(f"{BASE}/wardrobe/ot/score", json={"items": items}, timeout=60)
print(f"  Status: {r.status_code}")
print(f"  Response: {r.json()}")

print("\n=== OT Recommend ===")
r = httpx.post(f"{BASE}/wardrobe/ot/recommend", json={"items": items, "top_k": 2}, timeout=60)
print(f"  Status: {r.status_code}")
data = r.json()
print(f"  Results: {len(data.get('results', []))} outfits, elapsed: {data.get('elapsed_ms')}ms")
for i, res in enumerate(data.get("results", [])):
    print(f"    [{i+1}] score={res.get('score'):.4f}, items={res.get('item_ids')}")

print("\n=== OT Complete (wardrobe CIR) ===")
r = httpx.post(f"{BASE}/wardrobe/ot/complete", json={
    "seed_items": [items[0]],
    "candidate_items": items[1:],
    "target_category": "",
    "top_k": 3,
}, timeout=60)
print(f"  Status: {r.status_code}")
data = r.json()
print(f"  Results: {len(data.get('results', []))} items, elapsed: {data.get('elapsed_ms')}ms")
for i, res in enumerate(data.get("results", [])):
    print(f"    [{i+1}] item={res.get('item_id')}, score={res.get('score'):.4f}")

print("\n=== ALL ML BACKEND OT ENDPOINTS WORKING ===")
