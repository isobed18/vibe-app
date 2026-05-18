"""
sim_close_season.py — Aktif sezonu kapatır, ödülleri dağıtır.

Her lig için:
  - Top %10 → +500 XP, +200 RP, rank tier atla
  - Top %25 → +250 XP, +100 RP
  - Diğerleri → +50 XP (katılım ödülü)

Usage:
    python scripts/sim_close_season.py                          # aktif sezonu kapat
    python scripts/sim_close_season.py --season-id <ID>        # belirli sezon
    python scripts/sim_close_season.py --dry-run               # önizle, kaydetme
"""

import sys
import argparse
from datetime import datetime, timezone

sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.league import Season, SeasonStatus, League, LeagueMember
from vibe_api.models.user import User
from vibe_api.core.seasons import distribute_season_rewards


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--season-id", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Önizle, DB'ye kaydetme")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        now = datetime.now(timezone.utc)

        if args.season_id:
            season = db.query(Season).filter(Season.id == args.season_id).first()
        else:
            season = db.query(Season).filter(Season.status == SeasonStatus.active).first()

        if not season:
            print("❌ Aktif sezon bulunamadı.")
            return

        print(f"📅 Sezon: {season.name} (ID: {season.id})")
        print(f"   Başlangıç : {season.start_date}")
        print(f"   Bitiş     : {season.end_date}")
        print(f"   Durum     : {season.status.value}")

        if season.status == SeasonStatus.completed:
            print("⚠️  Bu sezon zaten kapatılmış.")
            return

        # Preview: standings per league
        leagues = db.query(League).filter(League.season_id == season.id).all()
        print(f"\n🏆 {len(leagues)} lig bulundu:\n")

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

            total = len(members)
            top10_cut = max(1, round(total * 0.10))
            top25_cut = max(1, round(total * 0.25))

            print(f"  {league.name} ({total} üye)")
            print(f"  {'#':<4} {'Kullanıcı':<18} {'Puan':<7} {'G':<4} {'M':<4} {'Ödül'}")
            print(f"  {'-'*60}")

            for i, (m, u) in enumerate(members):
                rank = i + 1
                if rank <= top10_cut:
                    reward = "👑 Top 10% → +500XP +200RP ↑Tier"
                elif rank <= top25_cut:
                    reward = "🥇 Top 25% → +250XP +100RP"
                else:
                    reward = "🎖️  Katılım → +50XP"
                print(f"  #{rank:<3} {u.username:<18} {m.points:<7} {m.wins:<4} {m.losses:<4} {reward}")
            print()

        if args.dry_run:
            print("🔍 Dry-run modu — hiçbir şey kaydedilmedi.")
            return

        # Confirm
        print("Bu sezonu kapatmak istediğinizden emin misiniz? [y/N]: ", end="", flush=True)
        try:
            confirm = input().strip().lower()
        except EOFError:
            confirm = "y"  # CI/script mode

        if confirm != "y":
            print("İptal edildi.")
            return

        print("\n⚙️  Ödüller dağıtılıyor...")
        result = distribute_season_rewards(db, season.id)

        season.status = SeasonStatus.completed
        db.commit()

        print(f"\n✅ Sezon kapatıldı!")
        print(f"   Top 10% ödülü alan : {result.get('top10_count', 0)} kullanıcı")
        print(f"   Top 25% ödülü alan : {result.get('top25_count', 0)} kullanıcı")
        print(f"   Katılım ödülü alan : {result.get('participation_count', 0)} kullanıcı")
        print(f"   Tier atlayan       : {result.get('promotions', 0)} kullanıcı")
        print(f"\n   Sezon durumu: {season.status.value}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
