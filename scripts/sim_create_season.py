"""
sim_create_season.py — Sezon + rank ligleri + vibe oluşturur.

Usage:
    python scripts/sim_create_season.py [--name "Spring 2026 S1"] [--weeks 4]
"""

import sys
import argparse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.league import Season, SeasonStatus
from vibe_api.models.vibe import Vibe
from vibe_api.core.seasons import create_rank_leagues, assign_users_to_rank_leagues


VIBE_PROMPTS = [
    ("Streetwear Night", "🌃"),
    ("Minimal Office Look", "💼"),
    ("Summer Festival", "☀️"),
    ("Monochrome Challenge", "⚫"),
    ("Old Money Weekend", "💰"),
    ("Campus Fit Battle", "🎓"),
    ("Y2K Revival", "💿"),
    ("Dark Academia", "📚"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default=f"Season {datetime.now().strftime('%B %Y')}")
    parser.add_argument("--weeks", type=int, default=4)
    parser.add_argument("--fast", action="store_true", help="Set vibe end to 10 min from now")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        now = datetime.now(timezone.utc)

        # Create season
        season = Season(
            name=args.name,
            start_date=now,
            end_date=now + timedelta(weeks=args.weeks),
            status=SeasonStatus.active,
        )
        db.add(season)
        db.flush()
        print(f"📅 Sezon oluşturuldu: {season.name} (ID: {season.id})")

        # Create rank leagues
        leagues = create_rank_leagues(db, season.id)
        print(f"🏆 {len(leagues)} rank ligi oluşturuldu:")
        for lg in leagues:
            print(f"   {lg.name} ({lg.rank_tier_requirement})")

        # Assign users
        added = assign_users_to_rank_leagues(db, season.id)
        print(f"👥 {added} kullanıcı rank ligine atandı")

        # Create first vibe
        prompt, emoji = VIBE_PROMPTS[0]
        vibe_end = now + timedelta(minutes=10) if args.fast else now + timedelta(days=7)
        vibe = Vibe(
            season_id=season.id,
            week_number=1,
            prompt_text=prompt,
            emoji=emoji,
            description=f"Bu haftanın vibesi: {prompt}",
            start_at=now,
            end_at=vibe_end,
        )
        db.add(vibe)
        db.flush()

        print(f"\n🎨 Vibe oluşturuldu:")
        print(f"   {emoji} {prompt}")
        print(f"   Başlangıç: {now.strftime('%Y-%m-%d %H:%M')} UTC")
        print(f"   Bitiş:     {vibe_end.strftime('%Y-%m-%d %H:%M')} UTC")

        db.commit()

        print(f"\n✅ Sezon hazır!")
        print(f"   Season ID : {season.id}")
        print(f"   Vibe ID   : {vibe.id}")
        print(f"\n   Sonraki adım: matchup oluşturmak için sim_week.py --season-id {season.id} --vibe-id {vibe.id}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
