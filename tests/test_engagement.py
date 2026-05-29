"""
test_engagement.py — Tests for engagement & security features added in the
comprehensive improvement pass.

Covers:
  • Daily streak (check-in idempotency, streak fields in profile)
  • Global leaderboard (top list, own-rank, metric switch)
  • Login brute-force rate limiting (429 after repeated failures)

Run with: pytest tests/test_engagement.py -v
(services must be running: docker compose up -d)
"""

import random
import string

import pytest


def random_suffix(n=8) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


@pytest.fixture
def fresh_user(client) -> dict:
    """A throwaway user created fresh for a single test (function-scoped)."""
    s = random_suffix()
    payload = {
        "username": f"eng_{s}",
        "email": f"eng_{s}@example.com",
        "password": "EngPass1!",
    }
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, f"register failed: {resp.text}"
    data = resp.json()
    return {
        "token": data["access_token"],
        "user_id": data["user"]["id"],
        "username": payload["username"],
        "email": payload["email"],
        "password": payload["password"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
    }


class TestStreak:
    def test_profile_has_streak_fields(self, client, auth_headers):
        resp = client.get("/auth/me", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "current_streak" in data
        assert "longest_streak" in data

    def test_check_in_starts_streak(self, client, fresh_user):
        resp = client.post("/auth/check-in", headers=fresh_user["headers"])
        assert resp.status_code == 200
        data = resp.json()
        # First ever check-in → streak is at least 1
        assert data["current_streak"] >= 1
        assert data["longest_streak"] >= data["current_streak"]
        assert data["checked_in_today"] is True

    def test_check_in_idempotent_same_day(self, client, fresh_user):
        first = client.post("/auth/check-in", headers=fresh_user["headers"]).json()
        second = client.post("/auth/check-in", headers=fresh_user["headers"]).json()
        # Second call on the same UTC day must not advance the streak again
        assert second["current_streak"] == first["current_streak"]
        assert second["checked_in_today"] is False
        assert second["xp_awarded"] == 0


class TestLeaderboard:
    def test_leaderboard_default_rank_points(self, client, auth_headers):
        resp = client.get("/users/leaderboard", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["metric"] == "rank_points"
        assert "entries" in data
        assert "me" in data
        assert isinstance(data["entries"], list)
        # Caller always gets their own standing
        assert "rank" in data["me"]
        assert data["me"]["is_me"] is True

    def test_leaderboard_xp_metric(self, client, auth_headers):
        resp = client.get("/users/leaderboard", params={"metric": "xp"}, headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json()["metric"] == "xp"

    def test_leaderboard_sorted_descending(self, client, auth_headers):
        resp = client.get("/users/leaderboard", params={"metric": "rank_points", "limit": 100}, headers=auth_headers)
        assert resp.status_code == 200
        scores = [e["rank_points"] for e in resp.json()["entries"]]
        assert scores == sorted(scores, reverse=True), "leaderboard not sorted desc"

    def test_leaderboard_invalid_metric_rejected(self, client, auth_headers):
        resp = client.get("/users/leaderboard", params={"metric": "bogus"}, headers=auth_headers)
        assert resp.status_code == 422

    def test_leaderboard_requires_auth(self, client):
        resp = client.get("/users/leaderboard")
        assert resp.status_code in (401, 403)


class TestAchievements:
    def test_catalog_shape(self, client, auth_headers):
        resp = client.get("/users/me/achievements", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "achievements" in data
        assert data["total_count"] == len(data["achievements"])
        assert data["total_count"] > 0
        a = data["achievements"][0]
        for key in ("code", "title", "emoji", "category", "threshold", "progress", "unlocked"):
            assert key in a

    def test_requires_auth(self, client):
        resp = client.get("/users/me/achievements")
        assert resp.status_code in (401, 403)

    def test_first_post_badge_unlocks_via_award(self, client, fresh_user):
        """
        A brand-new user has no badges. After the post-create XP award (which the
        content-service fires through the internal endpoint), the 'first_post'
        badge should be unlocked. We hit the internal endpoint directly on :8001.
        """
        import os
        import httpx

        user_svc = os.getenv("USER_SVC_URL", "http://localhost:8001")
        with httpx.Client(base_url=user_svc, timeout=10.0) as ic:
            before = client.get("/users/me/achievements", headers=fresh_user["headers"]).json()
            first_post = next(a for a in before["achievements"] if a["code"] == "first_post")
            assert first_post["unlocked"] is False

            r = ic.post(
                f"/internal/users/{fresh_user['user_id']}/award",
                json={"xp": 10, "rp": 0, "reason": "post_created"},
            )
            assert r.status_code == 200, r.text
            codes = [a["code"] for a in r.json().get("achievements_unlocked", [])]
            assert "first_post" in codes

            after = client.get("/users/me/achievements", headers=fresh_user["headers"]).json()
            fp = next(a for a in after["achievements"] if a["code"] == "first_post")
            assert fp["unlocked"] is True
            assert after["unlocked_count"] >= 1

    def test_award_is_idempotent(self, client, fresh_user):
        """Re-awarding the same event must not re-unlock an already-earned badge."""
        import os
        import httpx

        user_svc = os.getenv("USER_SVC_URL", "http://localhost:8001")
        with httpx.Client(base_url=user_svc, timeout=10.0) as ic:
            ic.post(f"/internal/users/{fresh_user['user_id']}/award",
                    json={"xp": 10, "rp": 0, "reason": "post_created"})
            second = ic.post(f"/internal/users/{fresh_user['user_id']}/award",
                             json={"xp": 10, "rp": 0, "reason": "post_created"})
            codes = [a["code"] for a in second.json().get("achievements_unlocked", [])]
            assert "first_post" not in codes  # already unlocked, not repeated


class TestLoginRateLimit:
    def test_repeated_failed_logins_get_throttled(self, client, fresh_user):
        """
        After enough wrong-password attempts for one identity, the endpoint must
        respond 429. The limiter counts only FAILED attempts (threshold 8/5min).
        """
        saw_429 = False
        for _ in range(12):
            resp = client.post("/auth/login", json={
                "email": fresh_user["email"],
                "password": "definitely-wrong",
            })
            if resp.status_code == 429:
                saw_429 = True
                break
            assert resp.status_code == 401
        assert saw_429, "expected a 429 after repeated failed logins"
