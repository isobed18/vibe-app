"""
sim_advance_time.py — Aktif vibe'nin bitiş zamanını şimdiye ayarlar.

Test için 1 haftayı anında bitirmek istediğinde kullan.

Usage:
    python scripts/sim_advance_time.py                  # aktif vibe'yi şimdi bitir
    python scripts/sim_advance_time.py --vibe-id <ID>   # belirli vibe
    python scripts/sim_advance_time.py --minutes 5      # 5 dakika sonraya ayarla
"""

import sys
import argparse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")

from vibe_api.database import SessionLocal, init_db
from vibe_api.models.vibe import Vibe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--vibe-id", default=None)
    parser.add_argument("--minutes", type=int, default=0, help="Dakika cinsinden gelecek (0 = şimdi)")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        now = datetime.now(timezone.utc)

        if args.vibe_id:
            vibe = db.query(Vibe).filter(Vibe.id == args.vibe_id).first()
        else:
            vibe = db.query(Vibe).filter(
                Vibe.start_at <= now,
                Vibe.end_at > now,
            ).order_by(Vibe.start_at.desc()).first()

            if not vibe:
                # Try most recently created
                vibe = db.query(Vibe).order_by(Vibe.created_at.desc()).first()

        if not vibe:
            print("❌ Aktif vibe bulunamadı.")
            return

        new_end = now + timedelta(minutes=args.minutes)
        old_end = vibe.end_at
        vibe.end_at = new_end
        db.commit()

        print(f"⏰ Vibe zamanı güncellendi:")
        print(f"   ID    : {vibe.id}")
        print(f"   Prompt: {vibe.emoji} {vibe.prompt_text}")
        print(f"   Eski bitiş: {old_end}")
        print(f"   Yeni bitiş: {new_end}")
        if args.minutes == 0:
            print(f"   ⚡ Vibe ŞIMDI BİTİYOR — resolve edebilirsin!")
        else:
            print(f"   Bitiş: {args.minutes} dakika sonra")

    finally:
        db.close()


if __name__ == "__main__":
    main()
