"""
sim_resolve_week.py — Aktif matchup'ları resolve eder, XP/RP dağıtır, standings günceller.

Usage:
    python scripts/sim_resolve_week.py                         # aktif vibe'nin tüm matchup'larını resolve et
    python scripts/sim_resolve_week.py --vibe-id <ID>          # belirli vibe
    python scripts/sim_resolve_week.py --league-id <ID>        # belirli lig
"""

import sys
import argparse
from datetime import datetime, timezone

sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.league import Matchup, MatchupStatus, LeagueMember, League
from vibe_api.models.vibe import Vibe
from vibe_api.models.user import User
from vibe_api.core.points import resolve_matchup, refresh_league_ranks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--vibe-id", default=None)
    parser.add_argument("--league-id", default=None)
    parser.add_argument("--force", action="store_true", help="Resolve even if vibe hasn't ended")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        now = datetime.now(timezone.utc)

        # Find vibe
        if args.vibe_id:
            vibe = db.query(Vibe).filter(Vibe.id == args.vibe_id).first()
        else:
            # Most recently ended vibe
            vibe = db.query(Vibe).filter(Vibe.end_at <= now).order_by(Vibe.end_at.desc()).first()

        if not vibe:
            print("❌ Bitirilecek vibe bulunamadı. --force ile çalıştır veya önce sim_advance_time.py kullan.")
            return

        vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at

        if not args.force and now < vibe_end:
            print(f"⚠️  Vibe henüz bitmedi (bitiş: {vibe_end}).")
            print(f"   Önce: python scripts/sim_advance_time.py")
            print(f"   Veya: --force ile zorla")
            return

        print(f"🎨 Vibe: {vibe.emoji} {vibe.prompt_text}")
        print(f"   ID: {vibe.id}")

        # Find unresolved matchups
        q = db.query(Matchup).filter(
            Matchup.vibe_id == vibe.id,
            Matchup.status != MatchupStatus.resolved,
        )
        if args.league_id:
            q = q.filter(Matchup.league_id == args.league_id)

        matchups = q.all()

        if not matchups:
            print("ℹ️  Çözülecek matchup bulunamadı.")
            return

        print(f"\n⚔️  {len(matchups)} matchup çözülüyor...\n")

        resolved = 0
        league_ids = set()

        for matchup in matchups:
            challenger = db.query(User).filter(User.id == matchup.challenger_id).first()
            opponent = db.query(User).filter(User.id == matchup.opponent_id).first()

            resolve_matchup(db, matchup)
            db.flush()

            winner = db.query(User).filter(User.id == matchup.winner_id).first() if matchup.winner_id else None
            result = "BERABERLIK" if not winner else f"{winner.username} KAZANDI"

            c_name = challenger.username if challenger else "?"
            o_name = opponent.username if opponent else "?"
            print(f"  {c_name} vs {o_name} → {result}")
            resolved += 1
            league_ids.add(matchup.league_id)

        # Refresh standings for all affected leagues
        for league_id in league_ids:
            refresh_league_ranks(db, league_id)

        db.commit()

        print(f"\n✅ {resolved} matchup çözüldü.")

        # Print updated standings per league
        for league_id in league_ids:
            league = db.query(League).filter(League.id == league_id).first()
            members = (
                db.query(LeagueMember, User)
                .join(User, LeagueMember.user_id == User.id)
                .filter(LeagueMember.league_id == league_id)
                .order_by(LeagueMember.points.desc())
                .all()
            )
            print(f"\n📊 {league.name if league else league_id} Puan Durumu:")
            print(f"   {'Rank':<5} {'Kullanıcı':<20} {'Puan':<8} {'G':<4} {'M':<4}")
            print(f"   {'-'*45}")
            for m, u in members:
                print(f"   #{m.rank or '?':<4} {u.username:<20} {m.points:<8} {m.wins:<4} {m.losses:<4}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
