"""Seed a clean presentation-ready demo state.

What it creates:
- 4 demo users: two female, two male
- one active weekly vibe
- mutual follows between demo users
- equal-ish ranked stats, streaks and profile data
- Polyvore wardrobe items for each user

It intentionally does NOT create posts, so the feed stays clean for a live demo.

Usage:
    python scripts/seed_presentation_demo.py
    python scripts/seed_presentation_demo.py --reset-db
    python scripts/seed_presentation_demo.py --polyvore-dir D:\\projects\\polyvore_outfits --per-slot 4
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import random
import subprocess
import sys
import textwrap
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = os.getenv("GATEWAY_URL", "http://localhost:8000")
PASSWORD = os.getenv("DEMO_PASSWORD", "vibe1234")

DEMO_USERS = [
    {
        "username": "aylin_demo",
        "email": "aylin.demo@example.com",
        "gender": "female",
        "bio": "Clean silhouettes, polished details, weekly vibe hunter.",
        "avatar_url": "https://i.pravatar.cc/256?img=47",
        "rank_points": 420,
        "rank_tier": "iron",
        "xp": 280,
        "level": 3,
        "post_streak": 5,
        "battle_streak": 1,
    },
    {
        "username": "defne_demo",
        "email": "defne.demo@example.com",
        "gender": "female",
        "bio": "Soft glam, smart casual and very serious shoe opinions.",
        "avatar_url": "https://i.pravatar.cc/256?img=32",
        "rank_points": 1110,
        "rank_tier": "bronze",
        "xp": 840,
        "level": 6,
        "post_streak": 4,
        "battle_streak": 2,
    },
    {
        "username": "mert_demo",
        "email": "mert.demo@example.com",
        "gender": "male",
        "bio": "Menswear basics, good coats, no lazy fits.",
        "avatar_url": "https://i.pravatar.cc/256?img=12",
        "rank_points": 1285,
        "rank_tier": "silver",
        "xp": 1320,
        "level": 9,
        "post_streak": 6,
        "battle_streak": 3,
    },
    {
        "username": "kaan_demo",
        "email": "kaan.demo@example.com",
        "gender": "male",
        "bio": "Street prep, sneakers, and ranked battles.",
        "avatar_url": "https://i.pravatar.cc/256?img=59",
        "rank_points": 1520,
        "rank_tier": "gold",
        "xp": 2150,
        "level": 13,
        "post_streak": 7,
        "battle_streak": 4,
    },
    {
        "username": "zeynep_demo",
        "email": "zeynep.demo@example.com",
        "gender": "female",
        "bio": "Editorial polish, crisp layers and confident color restraint.",
        "avatar_url": "https://i.pravatar.cc/256?img=44",
        "rank_points": 1780,
        "rank_tier": "platinum",
        "xp": 3250,
        "level": 18,
        "post_streak": 11,
        "battle_streak": 5,
    },
    {
        "username": "emre_demo",
        "email": "emre.demo@example.com",
        "gender": "male",
        "bio": "Quiet luxury coats, denim discipline and sneaker timing.",
        "avatar_url": "https://i.pravatar.cc/256?img=68",
        "rank_points": 2040,
        "rank_tier": "diamond",
        "xp": 4380,
        "level": 22,
        "post_streak": 14,
        "battle_streak": 7,
    },
    {
        "username": "selin_demo",
        "email": "selin.demo@example.com",
        "gender": "female",
        "bio": "High-low styling, strong accessories and ruthless fit checks.",
        "avatar_url": "https://i.pravatar.cc/256?img=25",
        "rank_points": 2260,
        "rank_tier": "master",
        "xp": 5900,
        "level": 28,
        "post_streak": 19,
        "battle_streak": 9,
    },
    {
        "username": "baran_demo",
        "email": "baran.demo@example.com",
        "gender": "male",
        "bio": "Tailoring, sportswear references and finals-level ranked energy.",
        "avatar_url": "https://i.pravatar.cc/256?img=11",
        "rank_points": 2475,
        "rank_tier": "grandmaster",
        "xp": 7600,
        "level": 34,
        "post_streak": 24,
        "battle_streak": 12,
    },
]

SLOT_TO_LABEL = {
    "tops": "top",
    "bottoms": "pants",
    "shoes": "feet",
    "outerwear": "jacket",
    "bags": "bag",
    "all-body": "dress",
}
WANTED_SLOTS = ["tops", "bottoms", "all-body", "shoes", "outerwear", "bags"]


def default_polyvore_dir() -> Path:
    return Path(os.getenv("POLYVORE_DIR") or ROOT / "data" / "polyvore_outfits")


def load_categories(polyvore_dir: Path) -> dict[str, dict[str, str]]:
    out = {}
    with open(polyvore_dir / "categories.csv", encoding="utf-8") as handle:
        for row in csv.reader(handle):
            if len(row) < 3 or row[0].strip().lower() == "category_id":
                continue
            cid, sub, main = row[0].strip(), row[1].strip(), row[2].strip().lower()
            out[cid] = {
                "sub": sub,
                "main": main,
                "gender": "male" if sub.lower().startswith("male") else "female",
            }
    return out


def login_or_register(client: httpx.Client, spec: dict) -> dict:
    try:
        resp = client.post(
            "/auth/register",
            json={
                "username": spec["username"],
                "email": spec["email"],
                "password": PASSWORD,
                "gender": spec["gender"],
            },
        )
        if resp.status_code == 201:
            data = resp.json()
        elif resp.status_code in (409, 422):
            data = client.post("/auth/login", json={"email": spec["email"], "password": PASSWORD}).json()
        else:
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError:
        data = client.post("/auth/login", json={"email": spec["email"], "password": PASSWORD}).json()

    token = data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.patch(
        "/auth/me",
        headers=headers,
        json={"bio": spec["bio"], "avatar_url": spec["avatar_url"], "gender": spec["gender"]},
    )
    return {"id": data["user"]["id"], "token": token, "headers": headers, **spec}


def seed_vibe(client: httpx.Client, headers: dict) -> dict:
    now = datetime.now(timezone.utc)
    body = {
        "week_number": int(now.strftime("%W")) + 1,
        "prompt_text": "Old Money Library Fit",
        "emoji": "📚",
        "description": "Tailored, polished, quiet luxury outfits for a ranked weekly vibe check.",
        "kind": "weekly",
        "start_at": (now - timedelta(hours=2)).isoformat(),
        "end_at": (now + timedelta(days=6)).isoformat(),
    }
    current = client.get("/vibes/current", headers=headers)
    if current.status_code == 200:
        return current.json()
    payload_json = json.dumps(body)
    code = f"""
import json
from datetime import datetime, timezone
from content_svc.database import SessionLocal
from content_svc.models.comment import Comment  # noqa: F401
from content_svc.models.like import Like  # noqa: F401
from content_svc.models.post import Post  # noqa: F401
from content_svc.models.rating import Rating  # noqa: F401
from content_svc.models.vibe import Vibe

payload = json.loads(r'''{payload_json}''')
db = SessionLocal()
try:
    vibe = Vibe(
        week_number=payload["week_number"],
        prompt_text=payload["prompt_text"],
        emoji=payload["emoji"],
        description=payload["description"],
        kind="weekly",
        start_at=datetime.fromisoformat(payload["start_at"]),
        end_at=datetime.fromisoformat(payload["end_at"]),
    )
    db.add(vibe)
    db.commit()
    db.refresh(vibe)
    end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
    hours = max(0, (end - datetime.now(timezone.utc)).total_seconds() / 3600)
    print(json.dumps({{
        "id": vibe.id,
        "week_number": vibe.week_number,
        "prompt_text": vibe.prompt_text,
        "emoji": vibe.emoji,
        "description": vibe.description,
        "kind": vibe.kind,
        "start_at": vibe.start_at.isoformat(),
        "end_at": vibe.end_at.isoformat(),
        "is_active": True,
        "hours_remaining": round(hours, 1),
    }}))
finally:
    db.close()
"""
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "content-service", "python3", "-c", textwrap.dedent(code)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not seed weekly vibe: {result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def mutual_follow(client: httpx.Client, people: list[dict]) -> None:
    for a in people:
        for b in people:
            if a["id"] == b["id"]:
                continue
            client.post(f"/follows/{b['id']}", headers=a["headers"])


def choose_polyvore(polyvore_dir: Path, gender: str, per_slot: int) -> list[dict]:
    cats = load_categories(polyvore_dir)
    meta = json.loads((polyvore_dir / "polyvore_item_metadata.json").read_text(encoding="utf-8"))
    images_dir = polyvore_dir / "images"
    by_slot = {slot: [] for slot in WANTED_SLOTS}
    for item_id, info in meta.items():
        cat = cats.get(str(info.get("category_id")))
        if not cat or cat["gender"] != gender or cat["main"] not in by_slot:
            continue
        img = images_dir / f"{item_id}.jpg"
        if img.exists():
            by_slot[cat["main"]].append((str(item_id), img))

    chosen = []
    rng = random.Random(42 if gender == "female" else 84)
    for slot, rows in by_slot.items():
        rng.shuffle(rows)
        for item_id, img in rows[:per_slot]:
            chosen.append(
                {
                    "source_item_id": item_id,
                    "source_image": str(img),
                    "label": SLOT_TO_LABEL[slot],
                    "name": f"Polyvore {slot} {item_id}",
                    "image_b64": base64.b64encode(img.read_bytes()).decode(),
                    "embedding_b64": "",
                    "dominant_colors": [],
                    "style_tags": ["polyvore", gender, slot],
                    "source": "polyvore_demo",
                }
            )
    return chosen


def seed_wardrobe(client: httpx.Client, person: dict, polyvore_dir: Path, per_slot: int) -> int:
    items = choose_polyvore(polyvore_dir, person["gender"], per_slot)
    resp = client.post(
        "/ai/wardrobe/items/seed",
        headers=person["headers"],
        json={"items": items, "clear_existing": True},
        timeout=120,
    )
    resp.raise_for_status()
    seed_user_service_wardrobe(person["id"], items)
    return resp.json().get("inserted", 0)


def seed_user_service_wardrobe(user_id: str, items: list[dict]) -> None:
    """Mirror demo items into user-service's wardrobe table, which the app reads."""
    rows = []
    for item in items:
        item_id = str(uuid.uuid4())
        object_key = f"{user_id}/{item_id}.jpg"
        rows.append(
            {
                "id": item_id,
                "user_id": user_id,
                "label": item["label"],
                "name": item["name"],
                "image_b64": item["image_b64"],
                "object_key": object_key,
                "dominant_colors": [],
                "style_tags": item["style_tags"],
                "source": "polyvore_demo",
            }
        )

    rows_json = json.dumps(rows)
    code = """
import base64
import json
import sys
from user_svc.database import SessionLocal
from user_svc.core.minio_client import S3_BUCKET_NAME, get_s3_client, upload_to_s3
from user_svc.models.wardrobe import WardrobeItem

rows = json.loads(sys.stdin.read())
db = SessionLocal()
try:
    s3_client = get_s3_client()
    try:
        s3_client.head_bucket(Bucket=S3_BUCKET_NAME)
    except Exception:
        s3_client.create_bucket(Bucket=S3_BUCKET_NAME)

    if rows:
        user_id = rows[0]["user_id"]
        db.query(WardrobeItem).filter(WardrobeItem.user_id == user_id).delete(synchronize_session=False)
    for row in rows:
        image_bytes = base64.b64decode(row["image_b64"])
        image_url = upload_to_s3(image_bytes, row["object_key"], "image/jpeg")
        if not image_url:
            raise RuntimeError(f"Could not upload wardrobe seed image {row['object_key']}")
        db.add(WardrobeItem(
            id=row["id"],
            user_id=row["user_id"],
            label=row["label"],
            name=row["name"],
            image_url=image_url,
            thumbnail_url=image_url,
            dominant_colors=json.dumps(row["dominant_colors"]),
            style_tags=json.dumps(row["style_tags"]),
            source=row["source"],
            ai_status="completed",
            s3_object_key=row["object_key"],
        ))
    db.commit()
finally:
    db.close()
"""
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "user-service", "python3", "-c", textwrap.dedent(code)],
        cwd=ROOT,
        check=False,
        input=rows_json,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not seed user-service wardrobe for {user_id}")


def patch_rank_stats(people: list[dict]) -> None:
    payload = {p["id"]: p for p in people}
    payload_json = json.dumps(payload)
    code = f"""
import json
from datetime import date, datetime, timezone
from user_svc.database import SessionLocal
from user_svc.models.user import User, RankTier
from user_svc.models.notification import Notification  # noqa: F401
from user_svc.models.follow import UserFollow  # noqa: F401
from user_svc.models.achievement import UserAchievement  # noqa: F401

payload = json.loads(r'''{payload_json}''')
db = SessionLocal()
try:
    for uid, spec in payload.items():
        u = db.query(User).filter(User.id == uid).first()
        if not u:
            continue
        u.rank_points = int(spec["rank_points"])
        u.rank_tier = RankTier(spec["rank_tier"])
        u.xp = int(spec["xp"])
        u.level = int(spec["level"])
        u.post_streak = int(spec["post_streak"])
        u.longest_post_streak = max(u.longest_post_streak or 0, u.post_streak)
        u.current_streak = max(u.current_streak or 0, u.post_streak)
        u.longest_streak = max(u.longest_streak or 0, u.current_streak)
        u.battle_streak = int(spec["battle_streak"])
        u.longest_battle_streak = max(u.longest_battle_streak or 0, u.battle_streak)
        u.battle_wins = 3 + int(spec["battle_streak"])
        u.weekly_battle_wins = 1 + int(spec["battle_streak"]) // 2
        u.posts_count = 0
        u.streak_week_key = datetime.now(timezone.utc).strftime("%G-W%V")
        u.streak_week_mask = "PPPPP--"
        u.last_post_date = date.today()
        u.last_active_date = date.today()
    db.commit()
finally:
    db.close()
"""
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "user-service", "python3", "-c", textwrap.dedent(code)],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not patch demo rank/streak stats inside user-service")


def clear_content_posts() -> None:
    code = """
from content_svc.database import SessionLocal
from content_svc.models.comment import Comment
from content_svc.models.like import Like
from content_svc.models.post import Post
from content_svc.models.rating import Rating
from content_svc.models.vibe import Vibe  # noqa: F401

db = SessionLocal()
try:
    comments = db.query(Comment).delete(synchronize_session=False)
    likes = db.query(Like).delete(synchronize_session=False)
    ratings = db.query(Rating).delete(synchronize_session=False)
    posts = db.query(Post).delete(synchronize_session=False)
    db.commit()
    print({"deleted_posts": posts, "deleted_ratings": ratings, "deleted_likes": likes, "deleted_comments": comments})
finally:
    db.close()
"""
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "content-service", "python3", "-c", textwrap.dedent(code)],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not clear content posts inside content-service")


def reset_demo_databases() -> None:
    """Hard reset app demo data across service-owned SQLite databases."""
    user_code = """
from user_svc.models import user, follow, notification, achievement, wardrobe  # noqa
from user_svc.database import SessionLocal
from user_svc.models.achievement import UserAchievement
from user_svc.models.follow import UserFollow
from user_svc.models.notification import Notification
from user_svc.models.user import User
from user_svc.models.wardrobe import WardrobeItem

db = SessionLocal()
try:
    counts = {
        "wardrobe": db.query(WardrobeItem).delete(synchronize_session=False),
        "achievements": db.query(UserAchievement).delete(synchronize_session=False),
        "notifications": db.query(Notification).delete(synchronize_session=False),
        "follows": db.query(UserFollow).delete(synchronize_session=False),
        "users": db.query(User).delete(synchronize_session=False),
    }
    db.commit()
    print(counts)
finally:
    db.close()
"""
    content_code = """
from content_svc.database import SessionLocal
from content_svc.models.comment import Comment
from content_svc.models.like import Like
from content_svc.models.post import Post
from content_svc.models.rating import Rating
from content_svc.models.vibe import Vibe

db = SessionLocal()
try:
    counts = {
        "comments": db.query(Comment).delete(synchronize_session=False),
        "likes": db.query(Like).delete(synchronize_session=False),
        "ratings": db.query(Rating).delete(synchronize_session=False),
        "posts": db.query(Post).delete(synchronize_session=False),
        "vibes": db.query(Vibe).delete(synchronize_session=False),
    }
    db.commit()
    print(counts)
finally:
    db.close()
"""
    league_code = """
from league_svc.database import SessionLocal
from league_svc.models.league import LeagueMember, Matchup, RankedQueueEntry

db = SessionLocal()
try:
    counts = {
        "queue": db.query(RankedQueueEntry).delete(synchronize_session=False),
        "matchups": db.query(Matchup).delete(synchronize_session=False),
        "members": db.query(LeagueMember).delete(synchronize_session=False),
    }
    db.commit()
    print(counts)
finally:
    db.close()
"""
    for service, code in (
        ("user-service", user_code),
        ("content-service", content_code),
        ("league-service", league_code),
    ):
        result = subprocess.run(
            ["docker", "compose", "exec", "-T", service, "python3", "-c", textwrap.dedent(code)],
            cwd=ROOT,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Could not reset {service}")


def seed_polyvore_swipe_deck(polyvore_dir: Path, per_slot: int) -> None:
    """Copy real Polyvore images into ai-service served swipe deck and register them."""
    deck_size = max(12, per_slot * 5)
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "seed_polyvore_swipe.py"),
            "--polyvore-dir",
            str(polyvore_dir),
            "--per-slot",
            str(deck_size),
        ],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not seed Polyvore swipe deck")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway", default=GATEWAY)
    parser.add_argument("--polyvore-dir", default=str(default_polyvore_dir()))
    parser.add_argument("--per-slot", type=int, default=4)
    parser.add_argument("--reset-db", action="store_true", help="delete users, posts, vibes, queue and battles before seeding")
    parser.add_argument("--keep-posts", action="store_true", help="do not clear posts/ratings/likes/comments")
    args = parser.parse_args()

    polyvore_dir = Path(args.polyvore_dir)
    if not (polyvore_dir / "polyvore_item_metadata.json").exists():
        raise SystemExit(f"Polyvore dataset not found: {polyvore_dir}")

    with httpx.Client(base_url=args.gateway, timeout=30) as client:
        if args.reset_db:
            reset_demo_databases()
        if not args.keep_posts:
            clear_content_posts()
        people = [login_or_register(client, spec) for spec in DEMO_USERS]
        vibe = seed_vibe(client, people[0]["headers"])
        mutual_follow(client, people)
        for person in people:
            inserted = seed_wardrobe(client, person, polyvore_dir, args.per_slot)
            print(f"wardrobe: {person['username']} -> {inserted} items")
        seed_polyvore_swipe_deck(polyvore_dir, args.per_slot)
        patch_rank_stats(people)

    print("\nPresentation demo ready.")
    print(f"Active vibe: {vibe.get('prompt_text')}")
    print(f"Password for all demo users: {PASSWORD}")
    for person in people:
        print(f"- {person['email']} / {PASSWORD} ({person['gender']}, {person['rank_tier']}, {person['rank_points']} RP)")


if __name__ == "__main__":
    main()
