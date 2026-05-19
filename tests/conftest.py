"""
Shared fixtures for Vibe microservices integration tests.

Requires services to be running:
  docker-compose up -d

Base URL defaults to http://localhost:8000 (gateway).
Override with VIBE_TEST_URL env var.
"""

import os
import random
import string
import pytest
import httpx

BASE_URL = os.getenv("VIBE_TEST_URL", "http://localhost:8000")


def random_suffix(n=6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE_URL


@pytest.fixture(scope="session")
def client() -> httpx.Client:
    """Shared httpx client for the test session."""
    with httpx.Client(base_url=BASE_URL, timeout=10.0) as c:
        yield c


@pytest.fixture(scope="session")
def registered_user(client) -> dict:
    """
    Create a unique test user and return {token, user_id, username, email, password}.
    Session-scoped so the same user is shared across tests in a module.
    """
    suffix = random_suffix()
    payload = {
        "username": f"tester_{suffix}",
        "email": f"tester_{suffix}@example.com",
        "password": "Test1234!",
    }
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, f"Register failed: {resp.text}"
    data = resp.json()
    return {
        "token": data["access_token"],
        "user_id": data["user"]["id"],
        "username": payload["username"],
        "email": payload["email"],
        "password": payload["password"],
    }


@pytest.fixture(scope="session")
def auth_headers(registered_user) -> dict:
    return {"Authorization": f"Bearer {registered_user['token']}"}


@pytest.fixture(scope="session")
def second_user(client) -> dict:
    """A second user for follow/battle tests."""
    suffix = random_suffix()
    payload = {
        "username": f"second_{suffix}",
        "email": f"second_{suffix}@example.com",
        "password": "Test5678!",
    }
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, f"Second user register failed: {resp.text}"
    data = resp.json()
    return {
        "token": data["access_token"],
        "user_id": data["user"]["id"],
        "username": payload["username"],
    }
