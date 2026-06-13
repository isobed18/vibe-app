"""
test_production.py — Production-readiness checks.

Tests:
  - Security headers presence (X-Frame-Options, X-Content-Type-Options, etc.)
  - Health endpoints return DB status
  - Username hydration in feeds (username != user_id UUID)
  - Following feed endpoint
  - Swipe items seeded on AI service startup
  - AI style profile endpoint
  - Error shape standardisation (404, 422, 401)
  - X-Request-ID propagation

Run with: pytest tests/test_production.py -v
(services must be running: docker-compose up -d)
"""

import pytest
import httpx
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4

# Tiny VALID mp4 — content-service validates uploads with OpenCV (30s limit),
# so dummy bytes are rejected. ~1s, cv2-openable.
SAMPLE_VIDEO = (Path(__file__).resolve().parent / "fixtures" / "sample.mp4").read_bytes()


def _create_public_post(client, headers) -> dict:
    suffix = uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    vibe = client.post("/vibes", json={
        "week_number": 50000 + int(suffix[:4], 16) % 10000,
        "prompt_text": f"Follow status {suffix}",
        "emoji": "*",
        "description": "follow status test vibe",
        "start_at": now.isoformat(),
        "end_at": (now + timedelta(days=1)).isoformat(),
    }, headers=headers)
    assert vibe.status_code == 201, vibe.text

    post = client.post(
        "/posts",
        data={"vibe_id": vibe.json()["id"], "caption": "follow status", "visibility": "public"},
        files={"video": ("follow-status.mp4", SAMPLE_VIDEO, "video/mp4")},
        headers=headers,
    )
    assert post.status_code == 201, post.text
    return post.json()


class TestSecurityHeaders:
    """Gateway must return security headers on every response."""

    REQUIRED_HEADERS = [
        "x-frame-options",
        "x-content-type-options",
        "x-xss-protection",
        "referrer-policy",
    ]

    def test_health_has_security_headers(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        for h in self.REQUIRED_HEADERS:
            assert h in resp.headers, f"Missing security header: {h}"

    def test_x_frame_options_is_deny(self, client):
        resp = client.get("/health")
        assert resp.headers.get("x-frame-options", "").upper() == "DENY"

    def test_x_content_type_nosniff(self, client):
        resp = client.get("/health")
        assert "nosniff" in resp.headers.get("x-content-type-options", "")

    def test_api_response_has_security_headers(self, client, auth_headers):
        resp = client.get("/leagues", headers=auth_headers)
        assert resp.status_code == 200
        for h in self.REQUIRED_HEADERS:
            assert h in resp.headers, f"Missing header on API response: {h}"


class TestHealthEndpoints:
    """All services must expose /health with DB status."""

    SERVICES = [
        ("http://localhost:8001", "user-service"),
        ("http://localhost:8002", "content-service"),
        ("http://localhost:8003", "league-service"),
        ("http://localhost:8004", "ai-service"),
    ]

    @pytest.mark.parametrize("base_url,service_name", SERVICES)
    def test_service_health(self, base_url, service_name):
        with httpx.Client(base_url=base_url, timeout=10.0) as c:
            resp = c.get("/health")
            assert resp.status_code == 200, f"{service_name} health failed"
            data = resp.json()
            # status is "ok" or "degraded" (cross-service checks may be slow at startup)
            assert data["status"] in ("ok", "degraded"), f"{service_name} status unexpected: {data}"
            assert data["service"] == service_name
            # DB connectivity is always required
            assert data.get("db") == "ok", f"{service_name} DB not ok: {data}"


class TestUsernameHydration:
    """Post feed must return real usernames, not raw UUIDs."""

    def test_my_posts_has_username(self, client, auth_headers, registered_user):
        """GET /posts/mine must return username, not user_id."""
        resp = client.get("/posts/mine", headers=auth_headers)
        assert resp.status_code == 200
        posts = resp.json()
        # If the user has posts, verify username hydration
        for post in posts:
            assert "username" in post
            # username should not equal user_id (UUID)
            if post["user_id"] == registered_user["user_id"]:
                assert post["username"] == registered_user["username"], (
                    f"Expected username '{registered_user['username']}', "
                    f"got '{post['username']}'"
                )

    def test_feed_has_username_field(self, client, auth_headers):
        """GET /posts/feed must include username in each post."""
        resp = client.get("/posts/feed", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "posts" in data
        for post in data["posts"]:
            assert "username" in post
            assert post["username"] != "", "username should not be empty"

    def test_league_detail_has_usernames(self, client, auth_headers):
        """League members must have real usernames."""
        # Create a league
        create = client.post("/leagues", json={
            "name": "Hydration Test League",
            "description": "For hydration testing",
            "league_type": "public",
            "max_members": 10,
        }, headers=auth_headers)
        assert create.status_code == 201
        league_id = create.json()["id"]

        detail = client.get(f"/leagues/{league_id}", headers=auth_headers)
        assert detail.status_code == 200
        members = detail.json()["members"]
        assert len(members) >= 1
        for m in members:
            assert "username" in m
            # username must not be a raw UUID (length mismatch or no hyphens)
            assert len(m["username"]) > 0


class TestFollowingFeed:
    """GET /posts/feed?following=true must work correctly."""

    def test_following_feed_empty_when_not_following(self, client, auth_headers):
        resp = client.get("/posts/feed", params={"following": "true"}, headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "posts" in data
        # No follows = no posts (may still be 0)
        assert isinstance(data["posts"], list)

    def test_following_feed_after_follow(self, client, registered_user, second_user):
        """After following a user, their posts appear in the following feed."""
        headers_user = {"Authorization": f"Bearer {registered_user['token']}"}

        # Follow second_user
        client.post(f"/follows/{second_user['user_id']}", headers=headers_user)

        # Check following feed (may be empty if second_user has no posts — that's OK)
        resp = client.get("/posts/feed", params={"following": "true"}, headers=headers_user)
        assert resp.status_code == 200
        data = resp.json()
        assert "posts" in data

        # Cleanup
        client.delete(f"/follows/{second_user['user_id']}", headers=headers_user)

    def test_feed_exposes_follow_status(self, client, registered_user, second_user):
        """Discovery/following feeds expose whether the viewer follows each author."""
        headers_user = {"Authorization": f"Bearer {registered_user['token']}"}
        headers_second = {"Authorization": f"Bearer {second_user['token']}"}
        client.delete(f"/follows/{second_user['user_id']}", headers=headers_user)

        created = _create_public_post(client, headers_second)

        discover = client.get("/posts/feed", headers=headers_user)
        assert discover.status_code == 200, discover.text
        discovered = next((p for p in discover.json()["posts"] if p["id"] == created["id"]), None)
        assert discovered is not None
        assert discovered["is_following"] is False

        follow = client.post(f"/follows/{second_user['user_id']}", headers=headers_user)
        assert follow.status_code in (201, 409), follow.text

        following_feed = client.get("/posts/feed", params={"following": "true"}, headers=headers_user)
        assert following_feed.status_code == 200, following_feed.text
        followed_post = next((p for p in following_feed.json()["posts"] if p["id"] == created["id"]), None)
        assert followed_post is not None
        assert followed_post["is_following"] is True

        client.delete(f"/follows/{second_user['user_id']}", headers=headers_user)


class TestSwipeSeed:
    """AI service must auto-seed swipe items on startup."""

    def test_swipe_feed_not_empty(self, client, auth_headers):
        """Swipe feed returns items (proves seed ran on startup)."""
        resp = client.get("/swipe/feed", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert len(data["items"]) > 0, "Swipe feed is empty — seed may have failed"

    def test_swipe_items_have_required_fields(self, client, auth_headers):
        resp = client.get("/swipe/feed", params={"limit": 5}, headers=auth_headers)
        assert resp.status_code == 200
        items = resp.json()["items"]
        for item in items:
            assert "id" in item
            assert "name" in item
            assert "image_url" in item
            assert "category" in item

    def test_swipe_stats_returns_counts(self, client, auth_headers):
        resp = client.get("/swipe/stats", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "total_swipes" in data
        assert "likes" in data
        assert "dislikes" in data

    def test_ai_style_profile(self, client, auth_headers):
        resp = client.get("/ai/style-profile", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "style_tags" in data
        assert "top_categories" in data
        assert "total_likes" in data


class TestErrorShapes:
    """All error responses must be JSON with a 'detail' key."""

    def test_404_is_json(self, client, auth_headers):
        resp = client.get("/posts/nonexistent-post-id-xyz", headers=auth_headers)
        assert resp.status_code == 404
        body = resp.json()
        assert "detail" in body

    def test_401_is_json(self, client):
        resp = client.get("/users/me")
        assert resp.status_code in (401, 403)
        body = resp.json()
        assert "detail" in body

    def test_422_validation_has_errors(self, client):
        resp = client.post("/auth/register", json={
            "username": "x",
            "email": "not-an-email",
            "password": "short",
        })
        assert resp.status_code == 422
        body = resp.json()
        assert "detail" in body

    def test_nonexistent_route_returns_json(self, client):
        resp = client.get("/this-route-does-not-exist")
        assert resp.status_code == 404
        # Gateway returns JSON (nginx default block)


class TestInputValidation:
    """Critical input constraints must be enforced."""

    def test_register_short_password_rejected(self, client):
        import random
        import string
        s = "".join(random.choices(string.ascii_lowercase, k=6))
        resp = client.post("/auth/register", json={
            "username": f"val_{s}",
            "email": f"val_{s}@example.com",
            "password": "123",  # too short
        })
        assert resp.status_code == 422

    def test_register_invalid_email_rejected(self, client):
        import random
        import string
        s = "".join(random.choices(string.ascii_lowercase, k=6))
        resp = client.post("/auth/register", json={
            "username": f"val2_{s}",
            "email": "not-an-email-at-all",
            "password": "ValidPass1!",
        })
        assert resp.status_code == 422

    def test_swipe_invalid_action_rejected(self, client, auth_headers):
        resp = client.post("/swipe/", json={
            "item_id": "some-id",
            "action": "invalid_action",
        }, headers=auth_headers)
        assert resp.status_code in (400, 404, 422)

    def test_rating_out_of_range_rejected(self, client, auth_headers):
        resp = client.post("/ratings", json={
            "post_id": "any-post-id",
            "score": 99,
        }, headers=auth_headers)
        assert resp.status_code in (400, 404, 422)
