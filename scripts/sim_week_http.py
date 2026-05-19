"""
sim_week_http.py — Full week simulation via HTTP API (microservice mode).

Works against the running docker-compose stack (gateway on port 8000).
Does NOT import vibe_api directly — uses HTTP calls only.

Simulates:
  1. Register/login N test users
  2. Create a season (as admin)
  3. Launch season (create rank leagues, assign users)
  4. Create a vibe
  5. Each user creates a post (empty MP4 placeholder)
  6. Simulate community ratings
  7. Generate + resolve matchups per league
  8. Print standings report

Usage:
  python scripts/sim_week_http.py [--users 10] [--base-url http://localhost:8000]

Options:
  --users N        Number of test users to create (default: 10)
  --base-url URL   Gateway base URL (default: http://localhost:8000)
  --admin-email    Admin email (default: admin@vibe.test)
  --admin-pass     Admin password (default: AdminPass123!)
  --dry-run        Print plan but don't execute
"""

import argparse
import random
import string
import time
import sys
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

# ─── Constants ────────────────────────────────────────────────────────────────

SAMPLE_USERNAMES = [
    "aria", "blaze", "cleo", "dex", "echo", "finn", "gaia", "hex",
    "iris", "jett", "kali", "leo", "mira", "noel", "onyx", "pax",
    "quinn", "rex", "sage", "teal", "uma", "vale", "wren", "xena",
    "yara", "zion",
]

VIBE_THEMES = [
    "Y2K Nostalgia", "Cottagecore Dreams", "Dark Academia", "Neon Dystopia",
    "Coastal Grandmother", "Gorpcore", "Quiet Luxury", "Barbiecore",
]


def random_suffix(n=4) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(msg: str):
    print(f"[{ts()}] {msg}")


# ─── HTTP helpers ─────────────────────────────────────────────────────────────

class VibeClient:
    def __init__(self, base_url: str, timeout: float = 15.0):
        self.client = httpx.Client(base_url=base_url, timeout=timeout)
        self.token: Optional[str] = None

    def auth_headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def post(self, path: str, **kwargs) -> httpx.Response:
        return self.client.post(path, headers=self.auth_headers(), **kwargs)

    def get(self, path: str, **kwargs) -> httpx.Response:
        return self.client.get(path, headers=self.auth_headers(), **kwargs)

    def put(self, path: str, **kwargs) -> httpx.Response:
        return self.client.put(path, headers=self.auth_headers(), **kwargs)

    def patch(self, path: str, **kwargs) -> httpx.Response:
        return self.client.patch(path, headers=self.auth_headers(), **kwargs)

    def close(self):
        self.client.close()


def register_or_login(client: VibeClient, username: str, email: str, password: str) -> Optional[dict]:
    """Register if not exists, then login. Returns user dict with token."""
    # Try register
    resp = client.client.post("/auth/register", json={
        "username": username, "email": email, "password": password,
    })
    if resp.status_code == 201:
        data = resp.json()
        return {"token": data["access_token"], **data["user"]}

    # Already registered — login
    if resp.status_code == 409:
        resp = client.client.post("/auth/login", json={"email": email, "password": password})
        if resp.status_code == 200:
            data = resp.json()
            return {"token": data["access_token"], **data["user"]}

    log(f"  ❌ Failed to register/login {username}: {resp.status_code} {resp.text[:100]}")
    return None


# ─── Main simulation ──────────────────────────────────────────────────────────

def run_sim(args):
    base_url = args.base_url
    n_users = args.users

    log(f"🚀 Vibe Week Simulation (HTTP mode)")
    log(f"   Gateway: {base_url}")
    log(f"   Users:   {n_users}")
    if args.dry_run:
        log("   DRY RUN — no changes will be made")
        return

    # Check gateway health
    with httpx.Client(base_url=base_url, timeout=10.0) as c:
        health = c.get("/health")
        if health.status_code != 200:
            log(f"❌ Gateway not reachable: {health.status_code}")
            sys.exit(1)
    log("✅ Gateway is healthy")

    # ── Step 1: Register/login test users ────────────────────────────────────
    log(f"\n📋 Step 1: Creating {n_users} test users...")
    suffix = random_suffix()
    users = []
    for i in range(n_users):
        name_base = SAMPLE_USERNAMES[i % len(SAMPLE_USERNAMES)]
        username = f"{name_base}_{suffix}_{i}"
        email = f"{username}@sim.vibe.test"
        password = "SimPass123!"

        with httpx.Client(base_url=base_url, timeout=10.0) as c:
            user = register_or_login(VibeClient(base_url), username, email, password)

        if user:
            users.append({"username": username, "email": email, "password": password, **user})
            log(f"  ✅ {username} ({user.get('id', '?')[:8]}...)")
        else:
            log(f"  ⚠️  Skipping {username}")

    if len(users) < 2:
        log("❌ Need at least 2 users to continue. Exiting.")
        sys.exit(1)

    # ── Step 2: Admin login ───────────────────────────────────────────────────
    log(f"\n🔑 Step 2: Admin login...")
    admin_client = VibeClient(base_url)
    admin_user = register_or_login(admin_client, "sim_admin", args.admin_email, args.admin_password)
    if not admin_user:
        log("⚠️  Admin login failed — using first sim user as admin")
        admin_user = users[0]
    admin_client.token = admin_user["token"]
    log(f"  Admin: {admin_user.get('username', 'unknown')}")

    # ── Step 3: Create season ─────────────────────────────────────────────────
    log(f"\n📅 Step 3: Creating season...")
    now = datetime.now(timezone.utc)
    season_resp = admin_client.post("/seasons", json={
        "name": f"Sim Season {random_suffix()}",
        "start_date": now.isoformat(),
        "end_date": (now + timedelta(days=30)).isoformat(),
    })
    if season_resp.status_code == 201:
        season = season_resp.json()
        log(f"  ✅ Season created: {season['name']} ({season['id'][:8]}...)")
    elif season_resp.status_code == 403:
        # Not admin — try to use existing active season
        log("  ⚠️  Not admin — looking for existing active season...")
        seasons_resp = admin_client.get("/seasons/active")
        if seasons_resp.status_code == 200:
            season = seasons_resp.json()
            log(f"  ℹ️  Using active season: {season.get('name', '?')}")
        else:
            log("  ❌ No active season available. Run as admin.")
            season = None
    else:
        log(f"  ⚠️  Season create: {season_resp.status_code} — {season_resp.text[:80]}")
        season = None

    # ── Step 4: Create a vibe ─────────────────────────────────────────────────
    log(f"\n🎨 Step 4: Creating vibe...")
    theme = random.choice(VIBE_THEMES)
    vibe_resp = admin_client.post("/vibes", json={
        "theme": theme,
        "description": f"Simulation vibe: {theme}",
        "start_at": now.isoformat(),
        "end_at": (now + timedelta(hours=24)).isoformat(),
        "is_active": True,
    })
    if vibe_resp.status_code in (200, 201):
        vibe = vibe_resp.json()
        log(f"  ✅ Vibe: '{theme}' ({vibe['id'][:8]}...)")
    else:
        # Try to get current vibe
        log(f"  ⚠️  Vibe create {vibe_resp.status_code} — trying current vibe...")
        current = admin_client.get("/vibes/current")
        vibe = current.json() if current.status_code == 200 else None
        if vibe:
            log(f"  ℹ️  Using current vibe: {vibe.get('theme', '?')}")
        else:
            log("  ⚠️  No vibe available — posts will be vibelessly created")
            vibe = {"id": None}

    # ── Step 5: Create a public league ───────────────────────────────────────
    log(f"\n🏆 Step 5: Creating simulation league...")
    league_resp = admin_client.post("/leagues", json={
        "name": f"Sim League {random_suffix()}",
        "description": "Auto-generated for simulation",
        "league_type": "public",
        "max_members": n_users + 5,
    })
    if league_resp.status_code == 201:
        league = league_resp.json()
        log(f"  ✅ League: {league['name']} ({league['id'][:8]}...)")
    else:
        log(f"  ❌ League create failed: {league_resp.status_code}")
        sys.exit(1)

    # ── Step 6: All users join league and create posts ────────────────────────
    log(f"\n📸 Step 6: Users join league and create posts...")
    post_ids = []
    for u in users:
        user_client = VibeClient(base_url)
        user_client.token = u["token"]

        # Join league (creator already in)
        join = user_client.post(f"/leagues/{league['id']}/join")
        # 201 = joined, 409 = already in — both OK

        # Create a post (multipart form with empty placeholder video bytes)
        try:
            post_payload = {
                "caption": f"Sim post by {u['username']} — {theme}",
                "visibility": "public",
            }
            if vibe.get("id"):
                post_payload["vibe_id"] = vibe["id"]
            if league.get("id"):
                post_payload["league_id"] = league["id"]

            post_resp = user_client.client.post(
                "/posts",
                data=post_payload,
                files={"video": ("sim.mp4", b"\x00" * 256, "video/mp4")},
                headers=user_client.auth_headers(),
                timeout=20.0,
            )
            if post_resp.status_code in (200, 201):
                post = post_resp.json()
                post_ids.append(post["id"])
                log(f"  ✅ {u['username']}: post {post['id'][:8]}...")
            else:
                log(f"  ⚠️  {u['username']}: post failed {post_resp.status_code} {post_resp.text[:60]}")
        except Exception as e:
            log(f"  ❌ {u['username']}: post error: {e}")

    log(f"  Created {len(post_ids)} posts")

    # ── Step 7: Simulate ratings ──────────────────────────────────────────────
    if post_ids:
        log(f"\n⭐ Step 7: Simulating ratings ({len(users)} raters × {len(post_ids)} posts)...")
        total_ratings = 0
        for rater in users:
            rater_client = VibeClient(base_url)
            rater_client.token = rater["token"]
            for post_id in post_ids:
                score = random.randint(2, 5)
                rate_resp = rater_client.post("/ratings", json={"post_id": post_id, "score": score})
                if rate_resp.status_code in (200, 201, 409):
                    total_ratings += 1
                time.sleep(0.02)  # Tiny delay to avoid overwhelming
        log(f"  Submitted {total_ratings} ratings")

    # ── Step 8: Generate matchups ─────────────────────────────────────────────
    log(f"\n⚔️  Step 8: Generating matchups...")
    vibe_id = vibe.get("id") or f"sim-vibe-{random_suffix()}"
    matchup_resp = admin_client.post(
        f"/leagues/{league['id']}/matchups/generate",
        params={"vibe_id": vibe_id},
    )
    if matchup_resp.status_code == 200:
        matchups = matchup_resp.json()
        log(f"  ✅ Generated {len(matchups)} matchups")
    elif matchup_resp.status_code == 409:
        log("  ℹ️  Matchups already generated for this vibe")
        matchups_list = admin_client.get(
            f"/leagues/{league['id']}/matchups",
            params={"vibe_id": vibe_id},
        )
        matchups = matchups_list.json() if matchups_list.status_code == 200 else []
    else:
        log(f"  ⚠️  Matchup generate: {matchup_resp.status_code} {matchup_resp.text[:80]}")
        matchups = []

    # ── Step 9: Resolve matchups ──────────────────────────────────────────────
    log(f"\n🏁 Step 9: Resolving matchups...")
    resolve_resp = admin_client.post(
        f"/leagues/{league['id']}/matchups/resolve",
        params={"vibe_id": vibe_id},
    )
    if resolve_resp.status_code == 200:
        resolved = resolve_resp.json()
        log(f"  ✅ Resolved {resolved.get('resolved', 0)} matchups")
    else:
        log(f"  ⚠️  Resolve: {resolve_resp.status_code} {resolve_resp.text[:80]}")

    # ── Step 10: Print final standings ───────────────────────────────────────
    log(f"\n📊 Final Standings — {league['name']}")
    log("=" * 60)
    detail_resp = admin_client.get(f"/leagues/{league['id']}")
    if detail_resp.status_code == 200:
        detail = detail_resp.json()
        members = detail.get("members", [])
        for m in members:
            rank = m.get("rank", "?")
            username = m.get("username", m.get("user_id", "?"))[:20]
            points = m.get("points", 0)
            wins = m.get("wins", 0)
            losses = m.get("losses", 0)
            tier = m.get("rank_tier", "?") or "?"
            print(f"  #{rank:>2} {username:<22} {points:>5} pts  {wins}W/{losses}L  [{tier}]")
    log("=" * 60)
    log(f"\n✅ Simulation complete! League: {league['id']}")
    log(f"   View at: GET /leagues/{league['id']}")
    admin_client.close()


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Vibe week simulation via HTTP API")
    parser.add_argument("--users", type=int, default=10, help="Number of sim users (default: 10)")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Gateway URL")
    parser.add_argument("--admin-email", default="admin@vibe.test", help="Admin email")
    parser.add_argument("--admin-password", default="AdminPass123!", help="Admin password")
    parser.add_argument("--dry-run", action="store_true", help="Print plan, don't execute")
    args = parser.parse_args()
    run_sim(args)


if __name__ == "__main__":
    main()
