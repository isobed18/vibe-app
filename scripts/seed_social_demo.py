"""
Seed a small social demo: a handful of named users (mixed gender) who all
follow each other (and the existing real users), plus a few OPEN battles so the
feed/leagues have something to show.

- Demo users are created via /auth/register (idempotent-ish: skips on 409).
- Existing real users (e.g. ishak, baba) are included via minted JWTs.
- Everyone mutually follows everyone (POST /follows/{id}).
- A few custom-challenge battles are opened (pending — vibe-optional).

Usage (stack up):
    python scripts/seed_social_demo.py
    python scripts/seed_social_demo.py --extra-user-id <id> --extra-user-id <id>
"""
from __future__ import annotations

import argparse
import itertools
import random
from datetime import datetime, timedelta, timezone

import httpx
from jose import jwt

GATEWAY = "http://localhost:8000"
SECRET = "vibe-dev-secret-change-in-production-32chars-min"

DEMO_USERS = [
    ("deniz_style", "female"), ("kaan_fit", "male"), ("elif_mode", "female"),
    ("mert_drip", "male"), ("zeynep_chic", "female"), ("emre_wear", "male"),
    ("ayse_vogue", "female"), ("can_outfit", "male"),
]
PASSWORD = "DemoPass1!"


def mint(uid: str) -> str:
    return jwt.encode({"sub": uid, "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                      SECRET, algorithm="HS256")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra-user-id", action="append", default=[],
                    help="existing user ids to include (e.g. ishak, baba)")
    ap.add_argument("--battles", type=int, default=5)
    args = ap.parse_args()

    # token per participant: {user_id: headers}
    people: dict[str, dict] = {}

    # 1. Create demo users (or log in if they already exist).
    for uname, gender in DEMO_USERS:
        email = f"{uname}@demo.vibe"
        r = httpx.post(f"{GATEWAY}/auth/register",
                       json={"username": uname, "email": email, "password": PASSWORD, "gender": gender},
                       timeout=15)
        if r.status_code == 201:
            d = r.json()
            people[d["user"]["id"]] = {"Authorization": f"Bearer {d['access_token']}"}
        elif r.status_code == 409:
            lr = httpx.post(f"{GATEWAY}/auth/login", json={"email": email, "password": PASSWORD}, timeout=15)
            if lr.status_code == 200:
                d = lr.json()
                people[d["user"]["id"]] = {"Authorization": f"Bearer {d['access_token']}"}
        else:
            print("register failed", uname, r.status_code, r.text[:120])

    # 2. Include existing real users via minted tokens.
    for uid in args.extra_user_id:
        people[uid] = {"Authorization": f"Bearer {mint(uid)}"}

    ids = list(people)
    print(f"participants: {len(ids)}")

    # 3. Everyone follows everyone (both directions).
    follows = 0
    for a, b in itertools.permutations(ids, 2):
        r = httpx.post(f"{GATEWAY}/follows/{b}", headers=people[a], timeout=10)
        if r.status_code in (200, 201):
            follows += 1
    print(f"created {follows} follow edges")

    # 4. Open a few battles (custom challenges, vibe-optional → pending/open).
    opened = 0
    pairs = list(itertools.permutations(ids, 2))
    random.shuffle(pairs)
    for a, b in pairs[: args.battles]:
        r = httpx.post(f"{GATEWAY}/battles/custom/challenge",
                       headers=people[a], json={"opponent_id": b}, timeout=10)
        if r.status_code == 200:
            opened += 1
    print(f"opened {opened} battles")
    print("Demo seeded.")


if __name__ == "__main__":
    main()
