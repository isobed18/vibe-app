from datetime import datetime, timezone
from sqlalchemy.orm import Session
from content_svc.config import POINTS


def calculate_post_points(avg_rating: float, rating_count: int, is_public: bool, created_at: datetime, vibe_end: datetime) -> dict:
    base = int(avg_rating * POINTS["base_per_star"])
    bonuses = {}

    if rating_count >= 10:
        bonuses["bonus_10_raters"] = POINTS["bonus_10_raters"]

    if is_public and rating_count >= 25:
        bonuses["bonus_25_raters_public"] = POINTS["bonus_25_raters_public"]

    hours_before_end = (vibe_end - created_at).total_seconds() / 3600
    if hours_before_end < POINTS["late_hours_threshold"]:
        bonuses["late_penalty"] = POINTS["late_penalty"]

    total = base + sum(bonuses.values())
    return {"base": base, "bonuses": bonuses, "total": max(0, total)}


def recalculate_post_points(db: Session, post):
    """
    Recalculates points for a post based on its current avg_rating and rating_count.
    NOTE: Points ledger updates are local to content-service only.
    XP updates belong to user-service and are not handled here.
    """
    from content_svc.models.vibe import Vibe

    vibe = db.query(Vibe).filter(Vibe.id == post.vibe_id).first()
    if not vibe:
        return

    breakdown = calculate_post_points(
        avg_rating=post.avg_rating,
        rating_count=int(post.rating_count),
        is_public=post.visibility == "public",
        created_at=post.created_at.replace(tzinfo=timezone.utc) if post.created_at.tzinfo is None else post.created_at,
        vibe_end=vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at,
    )

    # Store the computed points breakdown on the post for reference
    # Full points ledger (awarding to user) is handled by user-service
    # TODO: fire-and-forget HTTP call to user-service to award/update points
    post._points_breakdown = breakdown
