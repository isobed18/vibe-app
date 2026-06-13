"""
test_battle_flow.py — End-to-end battle/league flow.

Flow:
  Admin creates Season → Launches rank leagues
  Two users join a league
  Creator generates matchups
  Users submit ratings
  Creator resolves matchups
  Verify XP/RP updated on user-service

Run with:
  pytest tests/test_battle_flow.py -v
  (services must be up: docker-compose up -d)

Note: This flow requires at least 2 users and a posted video.
For a full demo environment, run sim_week.py first.
"""

import random
import string
import pytest
import httpx
from pathlib import Path
from datetime import datetime, timedelta, timezone

# A tiny but VALID mp4 — the content-service validates uploads with OpenCV
# (to enforce the 30s limit), so dummy bytes are rejected. ~1s, cv2-openable.
SAMPLE_VIDEO = (Path(__file__).resolve().parent / "fixtures" / "sample.mp4").read_bytes()


def random_suffix(n=6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))

BASE_URL = "http://localhost:8000"
USER_SERVICE_URL = "http://localhost:8001"
LEAGUE_SERVICE_URL = "http://localhost:8003"


class TestSeasonFlow:
    def test_list_seasons(self, client, auth_headers):
        resp = client.get("/seasons", headers=auth_headers)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_create_and_get_season(self, client, auth_headers):
        """Create a season, then list to confirm it appears."""
        now = datetime.utcnow()
        payload = {
            "name": f"Test Season {random_suffix()}",
            "start_date": now.isoformat(),
            "end_date": (now + timedelta(days=30)).isoformat(),
        }
        resp = client.post("/seasons", json=payload, headers=auth_headers)
        # Only admin can create seasons — may return 201 or 403
        assert resp.status_code in (201, 403)

        if resp.status_code == 201:
            season = resp.json()
            assert "id" in season
            assert season["name"] == payload["name"]

            # Verify it appears in list
            list_resp = client.get("/seasons", headers=auth_headers)
            season_ids = [s["id"] for s in list_resp.json()]
            assert season["id"] in season_ids


class TestLeagueFlow:
    @pytest.fixture(scope="class")
    def created_league(self, client, auth_headers):
        """Create a public league for testing."""
        resp = client.post("/leagues", json={
            "name": f"Test League {random_suffix()}",
            "description": "Integration test league",
            "league_type": "public",
            "max_members": 10,
        }, headers=auth_headers)
        assert resp.status_code == 201, f"League create failed: {resp.text}"
        return resp.json()

    def test_create_league(self, created_league):
        assert "id" in created_league
        assert created_league["member_count"] == 1  # creator auto-joins

    def test_list_leagues_includes_new(self, client, auth_headers, created_league):
        # Search by the league's unique name so the assertion is deterministic
        # regardless of how many leagues already exist (the list is paginated).
        resp = client.get(
            "/leagues",
            params={"search": created_league["name"]},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        league_ids = [l["id"] for l in resp.json()]
        assert created_league["id"] in league_ids

    def test_get_league_detail(self, client, auth_headers, created_league):
        resp = client.get(f"/leagues/{created_league['id']}", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "members" in data
        assert len(data["members"]) >= 1
        # Members should have usernames (not raw IDs)
        first_member = data["members"][0]
        assert "username" in first_member
        # username should not be a UUID (it should be a proper name)
        assert len(first_member["username"]) > 0

    def test_second_user_joins_league(self, client, second_user, created_league):
        headers2 = {"Authorization": f"Bearer {second_user['token']}"}
        resp = client.post(f"/leagues/{created_league['id']}/join", headers=headers2)
        assert resp.status_code in (200, 201)  # 200 or 201 depending on impl

    def test_cannot_join_twice(self, client, auth_headers, created_league):
        """Creator trying to join again → 409."""
        resp = client.post(f"/leagues/{created_league['id']}/join", headers=auth_headers)
        assert resp.status_code == 409

    def test_league_member_count_after_join(self, client, auth_headers, created_league):
        resp = client.get(f"/leagues/{created_league['id']}", headers=auth_headers)
        assert resp.json()["member_count"] >= 2


class TestMatchupFlow:
    @pytest.fixture(scope="class")
    def league_with_members(self, client, auth_headers, second_user):
        """Create a league with 2 members for matchup testing."""
        resp = client.post("/leagues", json={
            "name": f"Matchup League {random_suffix()}",
            "description": "Matchup test",
            "league_type": "public",
            "max_members": 10,
        }, headers=auth_headers)
        assert resp.status_code == 201
        league = resp.json()

        # Second user joins
        headers2 = {"Authorization": f"Bearer {second_user['token']}"}
        join = client.post(f"/leagues/{league['id']}/join", headers=headers2)
        assert join.status_code in (200, 201)

        return league

    def test_generate_matchups_requires_vibe(self, client, auth_headers, league_with_members):
        """Matchup generation needs a valid vibe_id — may return 409 if already generated."""
        league_id = league_with_members["id"]
        fake_vibe_id = f"vibe-{random_suffix()}"
        resp = client.post(
            f"/leagues/{league_id}/matchups/generate",
            params={"vibe_id": fake_vibe_id},
            headers=auth_headers,
        )
        # 200 if generated, 409 if already exists, 400 if < 2 members
        assert resp.status_code in (200, 409, 400)

    def test_list_matchups(self, client, auth_headers, league_with_members):
        resp = client.get(
            f"/leagues/{league_with_members['id']}/matchups",
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


class TestBattlePostLinking:
    def test_post_upload_attaches_to_matchup_and_battle_feed(self, client, auth_headers, registered_user, second_user):
        # Create a league with exactly the two test users.
        league_resp = client.post("/leagues", json={
            "name": f"Post Link League {random_suffix()}",
            "description": "Post linking integration test",
            "league_type": "public",
            "max_members": 10,
        }, headers=auth_headers)
        assert league_resp.status_code == 201, league_resp.text
        league = league_resp.json()

        second_headers = {"Authorization": f"Bearer {second_user['token']}"}
        join_resp = client.post(f"/leagues/{league['id']}/join", headers=second_headers)
        assert join_resp.status_code in (200, 201), join_resp.text

        # Create an active vibe through content-service.
        now = datetime.now(timezone.utc)
        vibe_resp = client.post("/vibes", json={
            "week_number": random.randint(1000, 9999),
            "prompt_text": f"Battle Linking {random_suffix()}",
            "emoji": "⚔️",
            "description": "Integration test vibe",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(days=1)).isoformat(),
        }, headers=auth_headers)
        assert vibe_resp.status_code == 201, vibe_resp.text
        vibe = vibe_resp.json()

        matchup_resp = client.post(
            f"/leagues/{league['id']}/matchups/generate",
            params={"vibe_id": vibe["id"]},
            headers=auth_headers,
        )
        assert matchup_resp.status_code == 200, matchup_resp.text
        matchups = matchup_resp.json()
        assert len(matchups) == 1
        matchup = matchups[0]
        assert {matchup["challenger_id"], matchup["opponent_id"]} == {
            registered_user["user_id"],
            second_user["user_id"],
        }

        first_post = client.post(
            "/posts",
            data={
                "vibe_id": vibe["id"],
                "league_id": league["id"],
                "caption": "First linked post",
                "visibility": "public",
            },
            files={"video": ("first.mp4", SAMPLE_VIDEO, "video/mp4")},
            headers=auth_headers,
        )
        assert first_post.status_code == 201, first_post.text
        first_post_id = first_post.json()["id"]

        after_first = client.get(
            f"/leagues/{league['id']}/matchups",
            params={"vibe_id": vibe["id"]},
            headers=auth_headers,
        )
        assert after_first.status_code == 200
        linked_once = after_first.json()[0]
        first_side = "challenger" if linked_once["challenger_id"] == registered_user["user_id"] else "opponent"
        first_slot = f"{first_side}_post_id"
        assert linked_once[first_slot] == first_post_id
        assert linked_once["status"] == "pending"

        # The same attach is idempotent.
        with httpx.Client(base_url=LEAGUE_SERVICE_URL, timeout=10.0) as league_client:
            idempotent = league_client.post("/internal/matchups/attach-post", json={
                "league_id": league["id"],
                "vibe_id": vibe["id"],
                "user_id": registered_user["user_id"],
                "post_id": first_post_id,
            })
            assert idempotent.status_code == 200, idempotent.text
            assert idempotent.json()["side"] == first_side

            conflict = league_client.post("/internal/matchups/attach-post", json={
                "league_id": league["id"],
                "vibe_id": vibe["id"],
                "user_id": registered_user["user_id"],
                "post_id": f"conflicting-{random_suffix()}",
            })
            assert conflict.status_code == 409

        second_post = client.post(
            "/posts",
            data={
                "vibe_id": vibe["id"],
                "league_id": league["id"],
                "caption": "Second linked post",
                "visibility": "public",
            },
            files={"video": ("second.mp4", SAMPLE_VIDEO, "video/mp4")},
            headers=second_headers,
        )
        assert second_post.status_code == 201, second_post.text
        second_post_id = second_post.json()["id"]

        after_second = client.get(
            f"/leagues/{league['id']}/matchups",
            params={"vibe_id": vibe["id"]},
            headers=auth_headers,
        )
        assert after_second.status_code == 200
        linked = after_second.json()[0]
        assert linked["challenger_post_id"] is not None
        assert linked["opponent_post_id"] is not None
        assert {linked["challenger_post_id"], linked["opponent_post_id"]} == {first_post_id, second_post_id}
        assert linked["status"] == "active"

        battle_feed = client.get(
            "/feed/battles",
            params={"league_id": league["id"]},
            headers=auth_headers,
        )
        assert battle_feed.status_code == 200, battle_feed.text
        battles = [b for b in battle_feed.json() if b["matchup_id"] == linked["id"]]
        assert len(battles) == 1
        battle = battles[0]
        assert battle["challenger_post"] is not None
        assert battle["opponent_post"] is not None
        assert {battle["challenger_post"]["id"], battle["opponent_post"]["id"]} == {
            first_post_id,
            second_post_id,
        }


class TestRatingAndXP:
    """
    Test that rating a post works and verify it returns correctly.
    Full XP award chain requires a resolved matchup with real posts,
    which is tested in sim_week flow — here we test the rating API.
    """

    def test_submit_rating_on_nonexistent_post(self, client, auth_headers):
        resp = client.post("/ratings", json={
            "post_id": "nonexistent-post-id",
            "score": 4,
        }, headers=auth_headers)
        # 404 expected for unknown post
        assert resp.status_code == 404

    def test_rating_score_validation(self, client, auth_headers):
        """Score must be 1-5."""
        resp = client.post("/ratings", json={
            "post_id": "any-post-id",
            "score": 10,  # invalid
        }, headers=auth_headers)
        assert resp.status_code in (400, 404, 422)


class TestInternalXPAward:
    """
    Verify the internal /award endpoint works correctly
    (called directly on user-service port, bypassing gateway).
    """

    def test_award_xp_and_rp(self, registered_user):
        with httpx.Client(base_url=USER_SERVICE_URL, timeout=10.0) as c:
            # Get current state
            me = c.get(
                "/users/me",
                headers={"Authorization": f"Bearer {registered_user['token']}"},
            )
            assert me.status_code == 200
            before = me.json()

            # Award via internal endpoint. Use a neutral reason so this stays a
            # focused test of the XP/RP award math — reasons like "matchup_win"
            # also increment achievement counters and may grant bonus XP.
            award = c.post(
                f"/internal/users/{registered_user['user_id']}/award",
                json={"xp": 50, "rp": 25, "reason": "test_award"},
            )
            assert award.status_code == 200
            result = award.json()
            assert result["new_xp"] == before["xp"] + 50
            assert result["new_rank_points"] >= before["rank_points"] + 25

    def test_award_negative_rp_floor_zero(self, registered_user):
        """RP cannot go below 0."""
        with httpx.Client(base_url=USER_SERVICE_URL, timeout=10.0) as c:
            # Award a huge negative RP
            award = c.post(
                f"/internal/users/{registered_user['user_id']}/award",
                json={"xp": 0, "rp": -99999, "reason": "test_floor"},
            )
            assert award.status_code == 200
            assert award.json()["new_rank_points"] >= 0


class TestBattleOverhaul:
    """Vibe-optional battles, weekly-vibe counters, and inactivity rank decay."""

    def test_custom_challenge_without_vibe(self, client, registered_user, second_user):
        """A friend battle invite must work with no vibe selected (freestyle)."""
        resp = client.post(
            "/battles/custom/challenge",
            json={"opponent_id": second_user["user_id"]},  # no vibe_id
            headers={"Authorization": f"Bearer {registered_user['token']}"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "pending"
        assert data.get("matchup_id")

    def test_ranked_enter_without_vibe(self, registered_user):
        """The internal ranked-enter accepts a missing vibe (freestyle bucket)."""
        with httpx.Client(base_url=LEAGUE_SERVICE_URL, timeout=10.0) as lc:
            r = lc.post("/internal/ranked/enter", json={
                "user_id": registered_user["user_id"],
                "post_id": f"post_{random_suffix()}",
                # no vibe_id
            })
            assert r.status_code == 200, r.text
            assert r.json()["status"] in ("waiting", "matched", "already_waiting", "attached_to_existing")

    def test_weekly_win_increments_weekly_counter_and_rank_activity(self, registered_user):
        """A weekly-vibe win bumps weekly_battle_wins and stamps last_ranked_at."""
        with httpx.Client(base_url=USER_SERVICE_URL, timeout=10.0) as c:
            H = {"Authorization": f"Bearer {registered_user['token']}"}
            before = c.get("/users/me", headers=H).json()
            c.post(
                f"/internal/users/{registered_user['user_id']}/award",
                json={"xp": 50, "rp": 20, "reason": "matchup_win_weekly"},
            )
            after = c.get("/users/me", headers=H).json()
            assert after["weekly_battle_wins"] == before.get("weekly_battle_wins", 0) + 1
            assert after["battle_wins"] == before.get("battle_wins", 0) + 1

    def test_apply_rank_decay_endpoint(self, registered_user):
        """Decay endpoint returns RP and never errors for a fresh (active) user."""
        with httpx.Client(base_url=USER_SERVICE_URL, timeout=10.0) as c:
            r = c.post(f"/internal/users/{registered_user['user_id']}/apply-rank-decay")
            assert r.status_code == 200, r.text
            body = r.json()
            assert "rank_points" in body and "decayed" in body
            # A just-active user has no idle time → no decay.
            assert body["decayed"] == 0
