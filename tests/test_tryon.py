"""
test_tryon.py — Tests for the Virtual Try-On endpoint, integration, and daily limit.

Run with:
  pytest tests/test_tryon.py -v
"""
import base64
import pytest
import io

@pytest.fixture
def fresh_user(client) -> dict:
    import random
    import string
    s = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    payload = {
        "username": f"try_{s}",
        "email": f"try_{s}@example.com",
        "password": "TryPass1!",
    }
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    return {
        "token": data["access_token"],
        "user_id": data["user"]["id"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
    }

def test_tryon_limit_flow(client, fresh_user):
    # 1. Seed a mock item into user's wardrobe
    # base64 for a 1x1 transparent/black GIF
    gif_b64 = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    seed_payload = {
        "items": [
            {
                "label": "top",
                "name": "Test Tryon Top",
                "image_b64": gif_b64,
                "embedding_b64": "0000000000000000",
                "dominant_colors": ["#000000"],
                "style_tags": ["minimalist"]
            }
        ],
        "clear_existing": True
    }
    seed_resp = client.post("/ai/wardrobe/items/seed", json=seed_payload, headers=fresh_user["headers"])
    assert seed_resp.status_code == 200

    # Retrieve the item to get its ID
    list_resp = client.get("/ai/wardrobe/items", headers=fresh_user["headers"])
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    garment_id = items[0]["id"]

    # Prepare mock person photo
    dummy_img = io.BytesIO(base64.b64decode(gif_b64))

    # 2. Call Try-On: 1st time (should succeed)
    tryon_resp_1 = client.post(
        "/ai/wardrobe/try-on",
        data={"garment_id": garment_id},
        files={"person_image": ("person.png", dummy_img, "image/png")},
        headers=fresh_user["headers"],
        timeout=180.0,  # real FASHN-VTON diffusion can take ~20s/call
    )
    assert tryon_resp_1.status_code == 200
    res_1 = tryon_resp_1.json()
    assert "image_b64" in res_1
    assert res_1["tries_left"] == 2

    # Reset dummy stream
    dummy_img.seek(0)

    # 3. Call Try-On: 2nd time (should succeed)
    tryon_resp_2 = client.post(
        "/ai/wardrobe/try-on",
        data={"garment_id": garment_id},
        files={"person_image": ("person.png", dummy_img, "image/png")},
        headers=fresh_user["headers"],
        timeout=180.0,  # real FASHN-VTON diffusion can take ~20s/call
    )
    assert tryon_resp_2.status_code == 200
    res_2 = tryon_resp_2.json()
    assert res_2["tries_left"] == 1

    # Reset dummy stream
    dummy_img.seek(0)

    # 4. Call Try-On: 3rd time (should succeed)
    tryon_resp_3 = client.post(
        "/ai/wardrobe/try-on",
        data={"garment_id": garment_id},
        files={"person_image": ("person.png", dummy_img, "image/png")},
        headers=fresh_user["headers"],
        timeout=180.0,  # real FASHN-VTON diffusion can take ~20s/call
    )
    assert tryon_resp_3.status_code == 200
    res_3 = tryon_resp_3.json()
    assert res_3["tries_left"] == 0

    # Reset dummy stream
    dummy_img.seek(0)

    # 5. Call Try-On: 4th time (should fail with 429)
    tryon_resp_4 = client.post(
        "/ai/wardrobe/try-on",
        data={"garment_id": garment_id},
        files={"person_image": ("person.png", dummy_img, "image/png")},
        headers=fresh_user["headers"],
        timeout=180.0,  # real FASHN-VTON diffusion can take ~20s/call
    )
    assert tryon_resp_4.status_code == 429
    assert "limit" in tryon_resp_4.json()["detail"].lower()
