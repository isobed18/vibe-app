from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from content_svc.models.post import Post, PostVisibility
from content_svc.models.vibe import Vibe


def is_rewardable_vibe(vibe: Any | None) -> bool:
    return vibe is None or (getattr(vibe, "kind", None) or "weekly") == "weekly"


def is_rewardable_post(db: Session, post: Post) -> bool:
    # Private posts do not earn rewards/streaks
    if post.visibility == PostVisibility.private or post.visibility == "private":
        return False
    if (post.league_id or "").strip() == "CUSTOM_BATTLES":
        return False
    if not post.vibe_id:
        return True
    vibe = getattr(post, "vibe", None)
    if vibe is None:
        vibe = db.query(Vibe).filter(Vibe.id == post.vibe_id).first()
    return is_rewardable_vibe(vibe)
