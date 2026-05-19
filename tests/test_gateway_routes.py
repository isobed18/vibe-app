"""
test_gateway_routes.py — Smoke-test all 15+ gateway routes.

Run with:
  pytest tests/test_gateway_routes.py -v
  (services must be up: docker-compose up -d)
"""

import random
import string
import pytest
import httpx


def random_suffix(n=6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


class TestGatewayHealth:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


class TestAuthRoutes:
    def test_register_and_login(self, client):
        """POST /auth/register then POST /auth/login."""
        s = random_suffix()
        reg = client.post("/auth/register", json={
            "username": f"smokeuser_{s}",
            "email": f"smokeuser_{s}@example.com",
            "password": "SmokePass1!",
        })
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        assert token

        login = client.post("/auth/login", json={
            "email": f"smokeuser_{s}@example.com",
            "password": "SmokePass1!",
        })
        assert login.status_code == 200
        assert login.json()["access_token"]

    def test_me_with_token(self, client, auth_headers):
        """GET /auth/me returns current user."""
        resp = client.get("/auth/me", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "id" in data
        assert "username" in data

    def test_me_without_token(self, client):
        """GET /auth/me without Bearer → 401/403."""
        resp = client.get("/auth/me")
        assert resp.status_code in (401, 403)


class TestUserRoutes:
    def test_users_me(self, client, auth_headers):
        resp = client.get("/users/me", headers=auth_headers)
        assert resp.status_code == 200
        assert "xp" in resp.json()

    def test_users_me_xp(self, client, auth_headers):
        resp = client.get("/users/me/xp", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "current_level" in data
        assert "progress_pct" in data

    def test_user_profile(self, client, auth_headers, registered_user):
        """GET /users/{user_id}/profile returns public profile."""
        resp = client.get(f"/users/{registered_user['user_id']}/profile", headers=auth_headers)
        assert resp.status_code == 200
        assert "username" in resp.json()


class TestNotificationRoutes:
    def test_list_notifications(self, client, auth_headers):
        resp = client.get("/notifications", headers=auth_headers)
        assert resp.status_code == 200
        # /notifications returns {notifications: [...], total, unread_count}
        data = resp.json()
        assert "notifications" in data
        assert isinstance(data["notifications"], list)


class TestSeasonRoutes:
    def test_list_seasons(self, client, auth_headers):
        resp = client.get("/seasons", headers=auth_headers)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


class TestLeagueRoutes:
    def test_list_leagues(self, client, auth_headers):
        resp = client.get("/leagues", headers=auth_headers)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


class TestBattleRoutes:
    def test_active_battles(self, client, auth_headers):
        resp = client.get("/battles/active", headers=auth_headers)
        assert resp.status_code == 200

    def test_battle_feed(self, client, auth_headers):
        resp = client.get("/feed/battles", headers=auth_headers)
        assert resp.status_code == 200


class TestPostRoutes:
    def test_posts_feed(self, client, auth_headers):
        resp = client.get("/posts/feed", headers=auth_headers)
        assert resp.status_code == 200
        # /posts/feed returns PostFeedPage: {posts: [...], total, page, has_more}
        data = resp.json()
        assert "posts" in data
        assert isinstance(data["posts"], list)


class TestSwipeRoutes:
    def test_swipe_feed(self, client, auth_headers):
        resp = client.get("/swipe/feed", headers=auth_headers)
        assert resp.status_code == 200

    def test_swipe_stats(self, client, auth_headers):
        resp = client.get("/swipe/stats", headers=auth_headers)
        assert resp.status_code == 200


class TestAIRoutes:
    def test_style_profile(self, client, auth_headers):
        resp = client.get("/ai/style-profile", headers=auth_headers)
        assert resp.status_code == 200


class TestInternalRoutes:
    """Internal endpoints should be callable within the network (tested via direct port)."""

    def test_internal_batch_users_via_direct_port(self, registered_user):
        """
        Call /internal/users?ids=... directly on user-service port 8001.
        (Not through gateway — internal routes are not exposed via nginx)
        """
        with httpx.Client(base_url="http://localhost:8001", timeout=10.0) as c:
            resp = c.get("/internal/users", params={"ids": registered_user["user_id"]})
            assert resp.status_code == 200
            data = resp.json()
            assert registered_user["user_id"] in data
            assert data[registered_user["user_id"]]["username"] == registered_user["username"]

    def test_internal_award_xp_via_direct_port(self, registered_user):
        """POST /internal/users/{id}/award on user-service port 8001."""
        with httpx.Client(base_url="http://localhost:8001", timeout=10.0) as c:
            resp = c.get("/users/me", headers={"Authorization": f"Bearer {registered_user['token']}"})
            xp_before = resp.json()["xp"]

            award = c.post(
                f"/internal/users/{registered_user['user_id']}/award",
                json={"xp": 10, "rp": 0, "reason": "test_award"},
            )
            assert award.status_code == 200
            assert award.json()["new_xp"] == xp_before + 10
