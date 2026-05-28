"""
seed_vibes_http.py — Seed vibes + test users via HTTP API (microservice mode).

Works against the running gateway (port 8000 by default).
Creates a test user, then seeds multiple vibes so posts can be made in the app.

Usage:
  python scripts/seed_vibes_http.py [--base-url http://localhost:8000] [--users 5]
"""

import argparse
import random
import string
import sys
from datetime import datetime, timedelta, timezone

import httpx

# ─── Vibe definitions ────────────────────────────────────────────────────────
# Free-form vibes: prompt_text can be a sentence, emoji combo, mood, anything.

SEED_VIBES = [
    {
        "week_number": 1,
        "prompt_text": "Streetwear After Dark 🌃",
        "emoji": "🌃",
        "description": "Show us your best night-out streetwear. Oversized fits, layered chains, bold sneakers — own the night.",
    },
    {
        "week_number": 2,
        "prompt_text": "Clean Girl Minimalism ✨",
        "emoji": "✨",
        "description": "Less is more. Neutral tones, sleek silhouettes, effortless elegance.",
    },
    {
        "week_number": 3,
        "prompt_text": "Y2K Fever Dream 💿🦋",
        "emoji": "💿",
        "description": "Low-rise, butterfly clips, baby tees, metallic everything. Channel 2003.",
    },
    {
        "week_number": 4,
        "prompt_text": "Dark Academia 📚🖤",
        "emoji": "📚",
        "description": "Tweed blazers, turtlenecks, plaid skirts, leather satchels. Scholarly and moody.",
    },
    {
        "week_number": 5,
        "prompt_text": "Coastal Grandmother Energy 🌊☕",
        "emoji": "🌊",
        "description": "Linen everything, straw hats, quiet luxury by the sea. Nancy Meyers aesthetic.",
    },
    {
        "week_number": 6,
        "prompt_text": "Gorpcore Trail Mix 🏔️🧥",
        "emoji": "🏔️",
        "description": "Technical fabrics meet city streets. Arc'teryx, Salomon, puffer vests — function is fashion.",
    },
    {
        "week_number": 7,
        "prompt_text": "Old Money Brunch 💰🥂",
        "emoji": "💰",
        "description": "Ralph Lauren polo vibes. Quiet wealth, no logos, just impeccable taste.",
    },
    {
        "week_number": 8,
        "prompt_text": "Grunge Revival 🎸⛓️",
        "emoji": "🎸",
        "description": "Flannel, ripped denim, combat boots, smudged eyeliner. Kurt Cobain would approve.",
    },
    {
        "week_number": 9,
        "prompt_text": "Coquette Princess 🎀🩰",
        "emoji": "🎀",
        "description": "Bows, lace, ballet flats, soft pink everything. Delicate and dreamy.",
    },
    {
        "week_number": 10,
        "prompt_text": "Techwear Dystopia 🖤⚡",
        "emoji": "⚡",
        "description": "All black, tactical vests, waterproof layers, utility straps. Cyberpunk on the streets.",
    },
    {
        "week_number": 11,
        "prompt_text": "Festival Boho 🌻🪶",
        "emoji": "🌻",
        "description": "Flowing fabrics, fringe, layered jewelry, earthy tones. Free spirit energy.",
    },
    {
        "week_number": 12,
        "prompt_text": "Monochrome Challenge ⚫⚪",
        "emoji": "⚫",
        "description": "One color head to toe. Show us how you play with texture and silhouette when color is off the table.",
    },
]

SAMPLE_USERNAMES = [
    "aria", "blaze", "cleo", "dex", "echo", "finn", "gaia", "hex",
    "iris", "jett", "kali", "leo", "mira", "noel", "onyx", "pax",
    "quinn", "rex", "sage", "teal", "uma", "vale", "wren", "xena",
    "yara", "zion",
]


def random_suffix(n=4) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(msg: str):
    print(f"[{ts()}] {msg}")


def register_or_login(base_url: str, username: str, email: str, password: str) -> dict | None:
    """Register if not exists, then login. Returns user dict with token."""
    with httpx.Client(base_url=base_url, timeout=10.0) as c:
        resp = c.post("/auth/register", json={
            "username": username, "email": email, "password": password,
        })
        if resp.status_code == 201:
            data = resp.json()
            return {"token": data["access_token"], **data["user"]}

        if resp.status_code == 409:
            resp = c.post("/auth/login", json={"email": email, "password": password})
            if resp.status_code == 200:
                data = resp.json()
                return {"token": data["access_token"], **data["user"]}

    log(f"  ❌ Failed to register/login {username}: {resp.status_code} {resp.text[:100]}")
    return None


def main():
    parser = argparse.ArgumentParser(description="Seed vibes + test users via HTTP")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Gateway URL")
    parser.add_argument("--users", type=int, default=5, help="Number of test users to create")
    parser.add_argument("--password", default="VibeTest123!", help="Password for test users")
    parser.add_argument("--vibes", type=int, default=3, help="Number of vibes to create (max 12)")
    args = parser.parse_args()

    log("🚀 Vibe Seed Script (HTTP mode)")
    log(f"   Gateway: {args.base_url}")

    # Check gateway health
    try:
        with httpx.Client(base_url=args.base_url, timeout=10.0) as c:
            health = c.get("/health")
            if health.status_code != 200:
                log(f"❌ Gateway not reachable: {health.status_code}")
                sys.exit(1)
    except httpx.ConnectError:
        log(f"❌ Cannot connect to {args.base_url}")
        sys.exit(1)
    log("✅ Gateway is healthy")

    # ── Step 1: Create test users ────────────────────────────────────────────
    log(f"\n👥 Step 1: Creating {args.users} test users...")
    suffix = random_suffix()
    users = []
    for i in range(args.users):
        name_base = SAMPLE_USERNAMES[i % len(SAMPLE_USERNAMES)]
        username = f"{name_base}_{suffix}_{i}"
        email = f"{username}@example.com"

        user = register_or_login(args.base_url, username, email, args.password)
        if user:
            users.append({"username": username, "email": email, "token": user["token"], **user})
            log(f"  ✅ {username}")
        else:
            log(f"  ⚠️  Skipped {username}")

    if not users:
        log("❌ No users created. Check gateway and user-service.")
        sys.exit(1)

    # Use first user as the vibe creator
    creator = users[0]
    headers = {"Authorization": f"Bearer {creator['token']}"}

    # ── Step 2: Create vibes ─────────────────────────────────────────────────
    n_vibes = min(args.vibes, len(SEED_VIBES))
    log(f"\n🎨 Step 2: Creating {n_vibes} vibes...")

    now = datetime.now(timezone.utc)
    created_vibes = []

    for i in range(n_vibes):
        vibe_def = SEED_VIBES[i]
        # Stagger vibes: first one is active now, rest are future weeks
        if i == 0:
            start = now - timedelta(hours=1)
            end = now + timedelta(days=7)
        else:
            start = now + timedelta(weeks=i)
            end = start + timedelta(days=7)

        payload = {
            "week_number": vibe_def["week_number"],
            "prompt_text": vibe_def["prompt_text"],
            "emoji": vibe_def["emoji"],
            "description": vibe_def["description"],
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
        }

        with httpx.Client(base_url=args.base_url, timeout=10.0) as c:
            resp = c.post("/vibes", json=payload, headers=headers)

        if resp.status_code == 201:
            vibe = resp.json()
            active = "🟢 ACTIVE" if i == 0 else "⏳ upcoming"
            created_vibes.append(vibe)
            log(f"  ✅ {vibe_def['emoji']} {vibe_def['prompt_text']}  [{active}]")
        else:
            log(f"  ❌ Failed: {resp.status_code} {resp.text[:80]}")

    # ── Step 3: Verify current vibe ──────────────────────────────────────────
    log("\n🔍 Step 3: Verifying current vibe...")
    with httpx.Client(base_url=args.base_url, timeout=10.0) as c:
        resp = c.get("/vibes/current", headers=headers)
        if resp.status_code == 200:
            current = resp.json()
            log(f"  ✅ Current vibe: {current.get('emoji', '')} {current['prompt_text']}")
            log(f"     Active: {current.get('is_active')}, Hours left: {current.get('hours_remaining')}")
        else:
            log(f"  ⚠️  No current vibe found: {resp.status_code}")

    # ── Summary ──────────────────────────────────────────────────────────────
    log(f"\n{'='*60}")
    log("✅ Seeding complete!")
    log(f"   Users created: {len(users)}")
    log(f"   Vibes created: {len(created_vibes)}")
    log(f"   Test password: {args.password}")
    log("\n   Test accounts:")
    for u in users[:3]:
        log(f"     {u['email']} / {args.password}")
    if len(users) > 3:
        log(f"     ... and {len(users) - 3} more")
    log(f"{'='*60}")


if __name__ == "__main__":
    main()
