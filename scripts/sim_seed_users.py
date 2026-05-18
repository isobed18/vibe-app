"""
sim_seed_users.py — Vibe test user seeder.

Creates N test users distributed across rank tiers with appropriate
XP and rank_points for each tier.

Usage:
    python scripts/sim_seed_users.py [--count 30] [--password vibe123]
"""

import sys
import argparse
sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.user import User, RankTier
from vibe_api.core.security import hash_password
from vibe_api.core.rank import RANK_THRESHOLDS, TIER_ORDER
import uuid
import random

# Distribution: (tier, count_fraction, xp_range, rp_range)
TIER_DISTRIBUTION = [
    ("iron",     0.33, (0, 80),       (0, 350)),
    ("bronze",   0.25, (100, 230),    (400, 750)),
    ("silver",   0.20, (250, 480),    (800, 1150)),
    ("gold",     0.13, (500, 950),    (1200, 1550)),
    ("platinum", 0.06, (1000, 1900),  (1600, 1950)),
    ("diamond",  0.03, (2000, 5000),  (2000, 2800)),
]

SAMPLE_NAMES = [
    "alex", "bella", "charlie", "diana", "evan", "fiona", "george", "hana",
    "ivan", "julia", "kaan", "luna", "max", "nora", "oscar", "petra",
    "quinn", "rosa", "sam", "tina", "ulku", "vera", "will", "xena",
    "yuki", "zara", "ahmet", "buse", "cem", "deniz", "emre", "fatma",
    "gizem", "halil", "irem", "jackie", "kemal", "leyla", "mehmet", "nil",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--password", default="vibe123")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        # Ensure there is at least one admin user
        admin = db.query(User).filter(User.is_admin == True).first()
        if not admin:
            admin = User(
                username="vibehoca",
                email="admin@vibe.app",
                password_hash=hash_password(args.password),
                is_admin=True,
                xp=9999,
                level=10,
                rank_tier=RankTier.diamond,
                rank_points=3000,
            )
            db.add(admin)
            db.flush()
            print(f"  ✅ Admin user created: vibehoca / {args.password}")

        # Calculate counts per tier
        created = 0
        used_names = set()

        for tier, fraction, xp_range, rp_range in TIER_DISTRIBUTION:
            count_for_tier = max(1, round(args.count * fraction))

            for _ in range(count_for_tier):
                if created >= args.count:
                    break

                # Pick unique username
                base = random.choice(SAMPLE_NAMES)
                num = random.randint(100, 999)
                username = f"{base}{num}"
                while username in used_names:
                    num = random.randint(100, 999)
                    username = f"{base}{num}"
                used_names.add(username)

                xp = random.randint(*xp_range)
                rp = random.randint(*rp_range)

                # Calculate level from XP
                from vibe_api.core.xp import calculate_level
                level = calculate_level(xp)

                user = User(
                    username=username,
                    email=f"{username}@sim.vibe.app",
                    password_hash=hash_password(args.password),
                    xp=xp,
                    level=level,
                    rank_tier=RankTier(tier),
                    rank_points=rp,
                    total_points=random.randint(0, rp * 2),
                )
                db.add(user)
                created += 1
                print(f"  + {username:20s} | {tier:8s} | XP:{xp:5d} | RP:{rp:5d} | Lv{level}")

        db.commit()
        print(f"\n✅ {created} kullanıcı oluşturuldu.")
        print(f"   Şifre: {args.password}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
