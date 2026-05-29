"""
Daily engagement streak.

Called whenever a user demonstrates activity (login, app check-in). Tracks a
consecutive-day streak that resets when a day is missed — the classic retention
hook (Duolingo / Snapchat style).

Streak bonus XP scales with the streak length (capped) to reward consistency
without runaway inflation.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from user_svc.models.user import User

# XP awarded per check-in: 5 XP × streak day, capped at a 7-day equivalent (35 XP).
STREAK_XP_PER_DAY = 5
STREAK_XP_CAP_DAYS = 7


def update_streak(db: Session, user: User, today: date | None = None) -> dict:
    """
    Update the user's daily streak based on `today`'s UTC date.

    Returns a dict describing the outcome:
      {
        "current_streak": int,
        "longest_streak": int,
        "checked_in_today": bool,   # True if this call advanced the streak
        "xp_awarded": int,
      }
    Does NOT commit — the caller owns the transaction.
    """
    today = today or date.today()
    last = user.last_active_date

    if last == today:
        # Already counted today — idempotent, no change, no extra XP.
        return {
            "current_streak": user.current_streak,
            "longest_streak": user.longest_streak,
            "checked_in_today": False,
            "xp_awarded": 0,
        }

    if last == today - timedelta(days=1):
        user.current_streak = (user.current_streak or 0) + 1
    else:
        # First ever check-in, or a day was missed → streak resets to 1.
        user.current_streak = 1

    user.last_active_date = today
    if user.current_streak > (user.longest_streak or 0):
        user.longest_streak = user.current_streak

    xp = STREAK_XP_PER_DAY * min(user.current_streak, STREAK_XP_CAP_DAYS)
    user.xp = (user.xp or 0) + xp
    # Recalculate level lazily to avoid a circular import at module load.
    from user_svc.core.xp import calculate_level
    user.level = calculate_level(user.xp)

    return {
        "current_streak": user.current_streak,
        "longest_streak": user.longest_streak,
        "checked_in_today": True,
        "xp_awarded": xp,
    }
