"""
Achievements API.

  GET /users/me/achievements   — the full badge catalog with the caller's
                                 unlock state and progress toward each badge.
  GET /users/me/streak         — the 7-fire weekly outfit-post streak view.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from user_svc.database import get_db
from user_svc.core.auth import get_current_user
from user_svc.core.achievements import ACHIEVEMENTS
from user_svc.core.post_streak import week_view
from user_svc.models.user import User
from user_svc.models.achievement import UserAchievement

router = APIRouter(prefix="/users", tags=["achievements"])


@router.get("/me/streak")
def my_streak(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The current ISO week's outfit-post streak, as a 7-day fire view."""
    return week_view(current_user)


@router.get("/me/achievements")
def my_achievements(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(UserAchievement)
        .filter(UserAchievement.user_id == current_user.id)
        .all()
    )
    unlocked_at = {r.code: r.unlocked_at for r in rows}

    items = []
    for ach in ACHIEVEMENTS:
        current = getattr(current_user, ach.metric, 0) or 0
        is_unlocked = ach.code in unlocked_at
        items.append({
            "code": ach.code,
            "title": ach.title,
            "description": ach.description,
            "emoji": ach.emoji,
            "category": ach.category,
            "xp_reward": ach.xp_reward,
            "threshold": ach.threshold,
            "progress": min(current, ach.threshold),
            "unlocked": is_unlocked,
            "unlocked_at": unlocked_at.get(ach.code),
        })

    return {
        "unlocked_count": len(unlocked_at),
        "total_count": len(ACHIEVEMENTS),
        "achievements": items,
    }
