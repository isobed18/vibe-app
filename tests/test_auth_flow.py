"""
test_auth_flow.py — End-to-end auth + social graph flow.

Flow:
  Register → Login → Me → Follow → Check Followers → Unfollow → Verify Unfollow

Run with:
  pytest tests/test_auth_flow.py -v
"""

import random
import string
import pytest
import httpx


def random_suffix(n=6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


BASE_URL = "http://localhost:8000"


class TestRegistration:
    def test_register_new_user(self, client):
        s = random_suffix()
        resp = client.post("/auth/register", json={
            "username": f"flow_{s}",
            "email": f"flow_{s}@example.com",
            "password": "FlowPass1!",
        })
        assert resp.status_code == 201
        body = resp.json()
        assert "access_token" in body
        assert body["user"]["username"] == f"flow_{s}"
        assert body["user"]["xp"] == 0
        assert body["user"]["level"] == 1

    def test_register_duplicate_email_fails(self, client, registered_user):
        resp = client.post("/auth/register", json={
            "username": "unique_uname_xyz",
            "email": registered_user["email"],  # same email
            "password": "Whatever1!",
        })
        assert resp.status_code == 409

    def test_register_duplicate_username_fails(self, client, registered_user):
        s = random_suffix()
        resp = client.post("/auth/register", json={
            "username": registered_user["username"],  # same username
            "email": f"unique_{s}@example.com",
            "password": "Whatever1!",
        })
        assert resp.status_code == 409


class TestLogin:
    def test_login_valid_credentials(self, client, registered_user):
        resp = client.post("/auth/login", json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        })
        assert resp.status_code == 200
        assert "access_token" in resp.json()

    def test_login_wrong_password(self, client, registered_user):
        resp = client.post("/auth/login", json={
            "email": registered_user["email"],
            "password": "WrongPass999!",
        })
        assert resp.status_code == 401

    def test_login_unknown_email(self, client):
        resp = client.post("/auth/login", json={
            "email": "nobody@example.com",
            "password": "anything",
        })
        assert resp.status_code == 401


class TestMeEndpoint:
    def test_get_me_authenticated(self, client, auth_headers, registered_user):
        resp = client.get("/auth/me", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == registered_user["user_id"]
        assert data["username"] == registered_user["username"]

    def test_get_users_me(self, client, auth_headers):
        resp = client.get("/users/me", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "xp" in data
        assert "level" in data
        assert "rank_tier" in data
        assert "followers_count" in data
        assert "following_count" in data

    def test_get_me_xp_progress(self, client, auth_headers):
        resp = client.get("/users/me/xp", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "current_level" in data
        assert "progress_pct" in data
        assert 0 <= data["progress_pct"] <= 100


class TestFollowFlow:
    def test_full_follow_unfollow_flow(self, client, registered_user, second_user):
        """
        Complete flow:
          user follows second_user
          second_user's followers list includes user
          user unfollows second_user
          second_user's followers list no longer includes user
        """
        headers_user = {"Authorization": f"Bearer {registered_user['token']}"}
        headers_second = {"Authorization": f"Bearer {second_user['token']}"}

        # Follow
        follow_resp = client.post(
            f"/follows/{second_user['user_id']}",
            headers=headers_user,
        )
        assert follow_resp.status_code == 201, f"Follow failed: {follow_resp.text}"

        # Check follower count increased
        me_resp = client.get("/users/me", headers=headers_user)
        assert me_resp.json()["following_count"] >= 1

        # Check second user's follower list
        followers_resp = client.get(
            f"/users/{second_user['user_id']}/followers",
            headers=headers_user,
        )
        assert followers_resp.status_code == 200
        follower_ids = [u["id"] for u in followers_resp.json()]
        assert registered_user["user_id"] in follower_ids

        # Unfollow
        unfollow_resp = client.delete(
            f"/follows/{second_user['user_id']}",
            headers=headers_user,
        )
        assert unfollow_resp.status_code == 200

        # Verify unfollowed
        followers_after = client.get(
            f"/users/{second_user['user_id']}/followers",
            headers=headers_user,
        )
        follower_ids_after = [u["id"] for u in followers_after.json()]
        assert registered_user["user_id"] not in follower_ids_after

    def test_cannot_follow_self(self, client, registered_user):
        headers = {"Authorization": f"Bearer {registered_user['token']}"}
        resp = client.post(f"/follows/{registered_user['user_id']}", headers=headers)
        assert resp.status_code == 400

    def test_double_follow_returns_409(self, client, registered_user, second_user):
        headers = {"Authorization": f"Bearer {registered_user['token']}"}
        # Follow once
        client.post(f"/follows/{second_user['user_id']}", headers=headers)
        # Follow again → 409
        resp = client.post(f"/follows/{second_user['user_id']}", headers=headers)
        assert resp.status_code == 409
        # Cleanup
        client.delete(f"/follows/{second_user['user_id']}", headers=headers)


class TestPublicProfile:
    def test_view_public_profile(self, client, auth_headers, second_user):
        resp = client.get(f"/users/{second_user['user_id']}/profile", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["username"] == second_user["username"]
        assert "is_following" in data

    def test_profile_not_found(self, client, auth_headers):
        resp = client.get("/users/nonexistent-user-id-xyz/profile", headers=auth_headers)
        assert resp.status_code == 404
