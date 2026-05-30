"""
Reset everyone's daily Virtual Try-On usage.

Clears the TryOnUsage rows in ai-service so every user's daily try-on count goes
back to zero. Runs the reset inside the ai-service container (where the DB +
ORM live).

    python scripts/reset_vto_usage.py                 # everyone, all dates
    python scripts/reset_vto_usage.py --today         # everyone, today only
    python scripts/reset_vto_usage.py --user-id <id>  # one user
"""
from __future__ import annotations

import argparse
import subprocess
import sys

CONTAINER = "wardrobeaware-ai-service-1"

INNER = r"""
import sys
from datetime import datetime, timezone
from ai_svc.models import swipe, wardrobe  # load metadata
from ai_svc.database import SessionLocal
from ai_svc.models.wardrobe import TryOnUsage
uid = sys.argv[1] or None
today_only = sys.argv[2] == "1"
db = SessionLocal()
q = db.query(TryOnUsage)
if uid:
    q = q.filter(TryOnUsage.user_id == uid)
if today_only:
    q = q.filter(TryOnUsage.usage_date == datetime.now(timezone.utc).strftime("%Y-%m-%d"))
n = q.delete()
db.commit()
print(f"reset {n} try-on usage row(s)")
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user-id", default="")
    ap.add_argument("--today", action="store_true")
    args = ap.parse_args()
    cmd = ["docker", "exec", CONTAINER, "python", "-c", INNER,
           args.user_id, "1" if args.today else "0"]
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
