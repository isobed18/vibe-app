"""Reset posts and ratings in the running content-service container.

Dev-only helper. It keeps users and vibes intact, but clears post submissions so
the same account can test the active vibe again.

Usage:
  python scripts/reset_posts_http.py
"""
from __future__ import annotations

import subprocess
import sys


RESET_CODE = r"""
from content_svc.database import SessionLocal
from content_svc.models.vibe import Vibe
from content_svc.models.rating import Rating
from content_svc.models.post import Post

db = SessionLocal()
try:
    ratings = db.query(Rating).delete(synchronize_session=False)
    posts = db.query(Post).delete(synchronize_session=False)
    db.commit()
    print({"deleted_posts": posts, "deleted_ratings": ratings})
finally:
    db.close()
"""


def main() -> int:
    cmd = ["docker", "compose", "exec", "-T", "content-service", "python", "-c", RESET_CODE]
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
