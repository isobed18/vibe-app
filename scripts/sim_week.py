"""
sim_week.py — Full week simulation for Vibe.

Simulates a complete week:
  1. Ensures admin + test users exist
  2. Creates season + rank leagues + vibe
  3. Generates matchups for all rank leagues
  4. Simulates users "uploading" posts (with placeholder video)
  5. Simulates community rating
  6. Fast-forwards time (sets vibe end to now)
  7. Resolves all matchups
  8. Prints final standings report

Usage:
    python scripts/sim_week.py [--users 20] [--fast] [--keep-season]

Options:
    --users N      Number of test users to seed (default: 20)
    --fast         Skip waiting, immediately end the vibe after setup
    --keep-season  Don't create a new season if one exists
"""

import sys
import os
import argparse
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.user import User, RankTier
from vibe_api.models.league import League, LeagueMember, Matchup, MatchupStatus, Season, SeasonStatus
from vibe_api.models.vibe import Vibe
from vibe_api.models.post import Post, PostVisibility
from vibe_api.models.rating import Rating
from vibe_api.core.points import resolve_matchup, refresh_league_ranks, recalculate_post_points
from vibe_api.core.seasons import create_rank_leagues, assign_users_to_rank_leagues
from vibe_api.core.xp import award_xp, XP_GAINS
from vibe_api.core.security import hash_password

PLACEHOLDER_VIDEO = "placeholder.mp4"  # Will be created as empty file


def ensure_placeholder_video():
    """Create a tiny placeholder video file for simulation."""
    upload_dir = Path("vibe_api/uploads/videos")
    upload_dir.mkdir(parents=True, exist_ok=True)
    placeholder = upload_dir / PLACEHOLDER_VIDEO
    if not placeholder.exists():
        # Create a minimal valid MP4 (empty file — backend won't play it but DB accepts it)
        placeholder.write_bytes(b"\x00" * 100)
    return f"/uploads/videos/{PLACEHOLDER_VIDEO}"


def seed_users(db, count: int, password: str) -> list:
    """Ensure test users exist, return all sim users."""
    from scripts.sim_seed_users import TIER_DISTRIBUTION, SAMPLE_NAMES
    from vibe_api.core.xp import calculate_level

    existing = db.query(User).count()
    if existing >= count + 1:  # +1 for admin
        users = db.query(User).filter(User.is_admin == False).all()
        print(f"  👥 {len(users)} mevcut kullanıcı kullanıldı")
        return users

    print(f"  🌱 {count} test kullanıcısı oluşturuluyor...")
    used_names = set(u.username for u in db.query(User).all())
    created = []

    for tier, fraction, xp_range, rp_range in TIER_DISTRIBUTION:
        count_for_tier = max(1, round(count * fraction))
        for _ in range(count_for_tier):
            if len(created) >= count:
                break
            base = random.choice(SAMPLE_NAMES)
            num = random.randint(100, 999)
            username = f"{base}{num}"
            while username in used_names:
                num = random.randint(100, 999)
                username = f"{base}{num}"
            used_names.add(username)

            xp = random.randint(*xp_range)
            rp = random.randint(*rp_range)
            level = calculate_level(xp)

            user = User(
                username=username,
                email=f"{username}@sim.vibe.app",
                password_hash=hash_password(password),
                xp=xp, level=level,
                rank_tier=RankTier(tier),
                rank_points=rp,
                total_points=random.randint(0, rp),
            )
            db.add(user)
            created.append(user)

    db.flush()
    print(f"  ✅ {len(created)} kullanıcı oluşturuldu")
    return created


def get_or_create_season(db, keep_existing: bool) -> Season:
    if keep_existing:
        season = db.query(Season).filter(Season.status == SeasonStatus.active).first()
        if season:
            print(f"  📅 Mevcut sezon kullanıldı: {season.name}")
            return season

    now = datetime.now(timezone.utc)
    season = Season(
        name=f"Sim Season {now.strftime('%Y-%m-%d %H:%M')}",
        start_date=now,
        end_date=now + timedelta(weeks=4),
        status=SeasonStatus.active,
    )
    db.add(season)
    db.flush()
    print(f"  📅 Yeni sezon: {season.name}")
    return season


def create_vibe(db, season_id: str, fast: bool) -> Vibe:
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=10) if fast else now + timedelta(days=7)
    vibe = Vibe(
        season_id=season_id,
        week_number=1,
        prompt_text="Streetwear Night",
        emoji="🌃",
        description="Bu simülasyonun vibesi: Streetwear Night",
        start_at=now,
        end_at=end,
    )
    db.add(vibe)
    db.flush()
    print(f"  🎨 Vibe: {vibe.emoji} {vibe.prompt_text} (bitiş: {end.strftime('%H:%M')})")
    return vibe


def generate_all_matchups(db, vibe: Vibe, leagues: list) -> int:
    total = 0
    for league in leagues:
        members = db.query(LeagueMember).filter(LeagueMember.league_id == league.id).all()
        if len(members) < 2:
            continue

        existing = db.query(Matchup).filter(
            Matchup.league_id == league.id,
            Matchup.vibe_id == vibe.id,
        ).count()
        if existing > 0:
            continue

        ids = [m.user_id for m in members]
        random.shuffle(ids)
        for i in range(0, len(ids) - 1, 2):
            m = Matchup(
                league_id=league.id,
                vibe_id=vibe.id,
                challenger_id=ids[i],
                opponent_id=ids[i + 1],
            )
            db.add(m)
            total += 1

    db.flush()
    return total


def simulate_posts(db, vibe: Vibe, video_url: str) -> int:
    """Create posts for users who are in matchups for this vibe."""
    matchups = db.query(Matchup).filter(
        Matchup.vibe_id == vibe.id,
        Matchup.status != MatchupStatus.resolved,
    ).all()

    user_ids = set()
    for m in matchups:
        user_ids.add(m.challenger_id)
        user_ids.add(m.opponent_id)

    created = 0
    for user_id in user_ids:
        existing = db.query(Post).filter(
            Post.user_id == user_id, Post.vibe_id == vibe.id
        ).first()
        if existing:
            continue

        member = db.query(LeagueMember).filter(LeagueMember.user_id == user_id).first()
        league_id = member.league_id if member else None

        post = Post(
            user_id=user_id,
            league_id=league_id,
            vibe_id=vibe.id,
            video_url=video_url,
            caption=f"Simülasyon postu 🌃",
            visibility=PostVisibility.public,
        )
        db.add(post)
        db.flush()

        award_xp(db, user_id, XP_GAINS["post_created"], "post_created", post.id)
        award_xp(db, user_id, XP_GAINS["first_post_week"], "first_post_week", post.id)
        created += 1

    db.flush()
    return created


def simulate_ratings(db, vibe: Vibe) -> int:
    """Simulate community rating — all users rate all posts they haven't rated."""
    posts = db.query(Post).filter(Post.vibe_id == vibe.id, Post.is_active == True).all()
    users = db.query(User).filter(User.is_active == True).all()
    user_ids = [u.id for u in users]

    total_ratings = 0
    for post in posts:
        raters = [uid for uid in user_ids if uid != post.user_id]
        # Each post gets rated by 30-70% of users
        sample_count = max(3, int(len(raters) * random.uniform(0.3, 0.7)))
        raters_sample = random.sample(raters, min(sample_count, len(raters)))

        for rater_id in raters_sample:
            exists = db.query(Rating).filter(
                Rating.rater_id == rater_id, Rating.post_id == post.id
            ).first()
            if exists:
                continue

            score = random.choices([1, 2, 3, 4, 5], weights=[5, 10, 20, 35, 30])[0]
            rating = Rating(rater_id=rater_id, post_id=post.id, score=score)
            db.add(rating)
            award_xp(db, post.user_id, score * 2, "rating_received", post.id)
            total_ratings += 1

        # Update post avg
        all_r = db.query(Rating).filter(Rating.post_id == post.id).all()
        if all_r:
            post.avg_rating = sum(r.score for r in all_r) / len(all_r)
            post.rating_count = len(all_r)
            recalculate_post_points(db, post)

    db.flush()
    return total_ratings


def resolve_all_matchups(db, vibe: Vibe) -> int:
    matchups = db.query(Matchup).filter(
        Matchup.vibe_id == vibe.id,
        Matchup.status != MatchupStatus.resolved,
    ).all()

    league_ids = set()
    for m in matchups:
        resolve_matchup(db, m)
        league_ids.add(m.league_id)

    for league_id in league_ids:
        refresh_league_ranks(db, league_id)

    return len(matchups)


def print_report(db, vibe: Vibe, leagues: list):
    print("\n" + "="*60)
    print("📊 HAFTA SONU RAPORU")
    print("="*60)

    for league in leagues:
        members = (
            db.query(LeagueMember, User)
            .join(User, LeagueMember.user_id == User.id)
            .filter(LeagueMember.league_id == league.id)
            .order_by(LeagueMember.points.desc())
            .all()
        )
        if not members:
            continue

        print(f"\n🏆 {league.name}")
        print(f"   {'#':<4} {'Kullanıcı':<18} {'Puan':<7} {'G':<4} {'M':<4} {'XP':<6} {'Rank'}")
        print(f"   {'-'*55}")
        for m, u in members[:5]:
            tier_emoji = {"iron": "🔩","bronze":"🥉","silver":"🥈","gold":"🥇","platinum":"💎","diamond":"👑"}
            t = u.rank_tier.value if hasattr(u.rank_tier, 'value') else u.rank_tier
            print(f"   #{m.rank or '?':<3} {u.username:<18} {m.points:<7} {m.wins:<4} {m.losses:<4} {u.xp:<6} {tier_emoji.get(t,'?')} {t}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--keep-season", action="store_true")
    parser.add_argument("--password", default="vibe123")
    args = parser.parse_args()

    print("🚀 VİBE HAFTALIK SİMÜLASYON BAŞLIYOR\n")
    init_db()
    db = SessionLocal()

    try:
        # 1. Admin
        admin = db.query(User).filter(User.is_admin == True).first()
        if not admin:
            admin = User(
                username="vibehoca", email="admin@vibe.app",
                password_hash=hash_password(args.password),
                is_admin=True, xp=9999, level=10,
                rank_tier=RankTier.diamond, rank_points=3000,
            )
            db.add(admin)
            db.flush()
            print(f"👤 Admin: vibehoca / {args.password}")

        # 2. Users
        print("\n1️⃣  Kullanıcılar:")
        seed_users(db, args.users, args.password)

        # 3. Season
        print("\n2️⃣  Sezon:")
        season = get_or_create_season(db, args.keep_season)
        leagues = create_rank_leagues(db, season.id)
        assigned = assign_users_to_rank_leagues(db, season.id)
        print(f"  👥 {assigned} kullanıcı liglere atandı")

        # 4. Vibe
        print("\n3️⃣  Vibe:")
        vibe = create_vibe(db, season.id, args.fast)

        # 5. Matchups
        print("\n4️⃣  Matchup'lar oluşturuluyor:")
        matchup_count = generate_all_matchups(db, vibe, leagues)
        print(f"  ⚔️  {matchup_count} matchup oluşturuldu")

        db.commit()

        # 6. Posts
        print("\n5️⃣  Postlar simüle ediliyor:")
        video_url = ensure_placeholder_video()
        post_count = simulate_posts(db, vibe, video_url)
        print(f"  📹 {post_count} post oluşturuldu")

        # 7. Ratings
        print("\n6️⃣  Rating'ler simüle ediliyor:")
        rating_count = simulate_ratings(db, vibe)
        print(f"  ⭐ {rating_count} rating verildi")
        db.commit()

        # 8. Fast-forward time
        if args.fast:
            print("\n7️⃣  Vibe zamanı şimdiye ayarlanıyor...")
            from datetime import datetime, timezone
            vibe.end_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.flush()

        # 9. Resolve
        print("\n8️⃣  Matchup'lar çözülüyor:")
        resolved = resolve_all_matchups(db, vibe)
        print(f"  ✅ {resolved} matchup çözüldü")
        db.commit()

        # 10. Report
        db.expire_all()
        print_report(db, vibe, leagues)

        print("\n" + "="*60)
        print("✅ Simülasyon tamamlandı!")
        print(f"   Sezon ID : {season.id}")
        print(f"   Vibe ID  : {vibe.id}")
        print(f"\n   Sezon kapatmak için:")
        print(f"   python scripts/sim_close_season.py --season-id {season.id}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
