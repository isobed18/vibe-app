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
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest

# Tiny VALID mp4 — content-service validates uploads with OpenCV (30s limit),
# so dummy bytes are rejected. ~1s, cv2-openable.
SAMPLE_VIDEO = (Path(__file__).resolve().parent / "fixtures" / "sample.mp4").read_bytes()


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


class TestInteractionNotifications:
    """
    A like / comment / rating on someone's post should notify the post owner.
    Notifications are dispatched in a background task (best-effort), so we poll.
    """

    def _make_post(self, client, headers) -> str:
        now = datetime.now(timezone.utc)
        vibe = client.post("/vibes", json={
            "week_number": random.randint(1000, 9999),
            "prompt_text": f"Notif test {random_suffix()}",
            "emoji": "📸",
            "description": "notif test vibe",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(days=1)).isoformat(),
        }, headers=headers)
        assert vibe.status_code == 201, vibe.text
        post = client.post(
            "/posts",
            data={"vibe_id": vibe.json()["id"], "caption": "notif test", "visibility": "public"},
            files={"video": ("v.mp4", SAMPLE_VIDEO, "video/mp4")},
            headers=headers,
        )
        assert post.status_code == 201, post.text
        return post.json()["id"]

    def _poll_for(self, client, headers, ntype: str, related_id: str, tries=15):
        for _ in range(tries):
            resp = client.get("/notifications", headers=headers)
            assert resp.status_code == 200
            for n in resp.json()["notifications"]:
                if n["type"] == ntype and n["related_id"] == related_id:
                    return n
            time.sleep(0.3)
        return None

    def test_like_notifies_owner(self, client, fresh_user):
        # A second actor likes the owner's post.
        s = random_suffix()
        reg = client.post("/auth/register", json={
            "username": f"liker_{s}", "email": f"liker_{s}@example.com", "password": "EngPass1!",
        })
        assert reg.status_code == 201
        actor_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        post_id = self._make_post(client, fresh_user["headers"])
        like = client.post(f"/posts/{post_id}/like", headers=actor_headers)
        assert like.status_code == 200 and like.json()["liked"] is True

        notif = self._poll_for(client, fresh_user["headers"], "post_like", post_id)
        assert notif is not None, "owner never received a post_like notification"

    def test_self_like_does_not_notify(self, client, fresh_user):
        post_id = self._make_post(client, fresh_user["headers"])
        like = client.post(f"/posts/{post_id}/like", headers=fresh_user["headers"])
        assert like.status_code == 200
        # Give any (erroneous) background task time to fire, then assert none exists.
        time.sleep(1.0)
        resp = client.get("/notifications", headers=fresh_user["headers"])
        assert resp.status_code == 200
        assert not any(
            n["type"] == "post_like" and n["related_id"] == post_id
            for n in resp.json()["notifications"]
        ), "self-like must not create a notification"


class TestEngagementXP:
    """
    XP (level progression) is awarded for engagement, separately from RP (rank).
    Likes/comments received and ratings given/received all grant XP via the
    user-service internal award endpoint in a background task — so we poll the
    owner's /auth/me xp and assert it strictly increases (achievement bonuses
    may add more, so we don't assert exact deltas). RP must NOT change.
    """

    def _make_post(self, client, headers) -> str:
        now = datetime.now(timezone.utc)
        vibe = client.post("/vibes", json={
            "week_number": random.randint(1000, 9999),
            "prompt_text": f"XP test {random_suffix()}",
            "emoji": "📸",
            "description": "xp test vibe",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(days=1)).isoformat(),
        }, headers=headers)
        assert vibe.status_code == 201, vibe.text
        post = client.post(
            "/posts",
            data={"vibe_id": vibe.json()["id"], "caption": "xp test", "visibility": "public"},
            files={"video": ("v.mp4", SAMPLE_VIDEO, "video/mp4")},
            headers=headers,
        )
        assert post.status_code == 201, post.text
        return post.json()["id"]

    def _xp_rp(self, client, headers):
        me = client.get("/auth/me", headers=headers).json()
        return me["xp"], me["rank_points"]

    def _poll_xp_increase(self, client, headers, baseline_xp, tries=20):
        for _ in range(tries):
            xp, _ = self._xp_rp(client, headers)
            if xp > baseline_xp:
                return xp
            time.sleep(0.3)
        return None

    def test_like_received_awards_xp_not_rp(self, client, fresh_user):
        s = random_suffix()
        reg = client.post("/auth/register", json={
            "username": f"xliker_{s}", "email": f"xliker_{s}@example.com", "password": "EngPass1!",
        })
        actor_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        post_id = self._make_post(client, fresh_user["headers"])
        base_xp, base_rp = self._xp_rp(client, fresh_user["headers"])

        like = client.post(f"/posts/{post_id}/like", headers=actor_headers)
        assert like.status_code == 200 and like.json()["liked"] is True

        new_xp = self._poll_xp_increase(client, fresh_user["headers"], base_xp)
        assert new_xp is not None, "owner XP never increased after a like"
        _, new_rp = self._xp_rp(client, fresh_user["headers"])
        assert new_rp == base_rp, "a like must not change rank points"

    def test_rating_awards_xp_to_both_parties(self, client, fresh_user):
        s = random_suffix()
        reg = client.post("/auth/register", json={
            "username": f"xrater_{s}", "email": f"xrater_{s}@example.com", "password": "EngPass1!",
        })
        rater_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        post_id = self._make_post(client, fresh_user["headers"])
        owner_base_xp, owner_base_rp = self._xp_rp(client, fresh_user["headers"])
        rater_base_xp, _ = self._xp_rp(client, rater_headers)

        r = client.post("/ratings", json={"post_id": post_id, "score": 5}, headers=rater_headers)
        assert r.status_code == 201, r.text

        owner_new = self._poll_xp_increase(client, fresh_user["headers"], owner_base_xp)
        rater_new = self._poll_xp_increase(client, rater_headers, rater_base_xp)
        assert owner_new is not None, "owner XP never increased after receiving a rating"
        assert rater_new is not None, "rater XP never increased after giving a rating"
        _, owner_new_rp = self._xp_rp(client, fresh_user["headers"])
        assert owner_new_rp == owner_base_rp, "a rating must not change rank points"


class TestPostStreak:
    """Sharing an outfit advances the daily post streak + 7-fire week view."""

    def _make_post(self, client, headers) -> str:
        now = datetime.now(timezone.utc)
        vibe = client.post("/vibes", json={
            "week_number": random.randint(1000, 9999),
            "prompt_text": f"Streak test {random_suffix()}",
            "emoji": "📸", "description": "streak vibe",
            "start_at": now.isoformat(), "end_at": (now + timedelta(days=1)).isoformat(),
        }, headers=headers)
        assert vibe.status_code == 201, vibe.text
        post = client.post(
            "/posts",
            data={"vibe_id": vibe.json()["id"], "caption": "streak", "visibility": "public"},
            files={"video": ("v.mp4", SAMPLE_VIDEO, "video/mp4")},
            headers=headers,
        )
        assert post.status_code == 201, post.text
        return post.json()["id"]

    def test_streak_endpoint_shape(self, client, fresh_user):
        resp = client.get("/users/me/streak", headers=fresh_user["headers"])
        assert resp.status_code == 200
        data = resp.json()
        assert "days" in data and len(data["days"]) == 7
        assert data["post_streak"] == 0
        assert data["saves_remaining"] == 2
        for d in data["days"]:
            assert d["status"] in ("posted", "frozen", "missed", "today", "future")

    def test_posting_advances_streak(self, client, fresh_user):
        self._make_post(client, fresh_user["headers"])
        # register-post runs fire-and-forget on the content side → poll.
        advanced = False
        for _ in range(20):
            data = client.get("/users/me/streak", headers=fresh_user["headers"]).json()
            if data["post_streak"] >= 1:
                advanced = True
                today = next(d for d in data["days"] if d["status"] in ("posted", "frozen"))
                assert today["status"] == "posted"
                break
            time.sleep(0.3)
        assert advanced, "post streak never advanced after sharing an outfit"

    def test_streak_requires_auth(self, client):
        assert client.get("/users/me/streak").status_code in (401, 403)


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
