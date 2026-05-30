"""
Daily Battle participation streak.
Tracks consecutive days of active battle participation (entering queue, getting matched, etc.).
"""
from __future__ import annotations
from datetime import date, timedelta
from sqlalchemy.orm import Session
from user_svc.models.user import User

def register_battle_participation(db: Session, user: User, today: date | None = None) -> dict:
    """
    Register battle participation and update the daily battle streak.
    Similar to daily check-in streak.
    """
    today = today or date.today()
    last = user.last_battle_date

    if last == today:
        return {
            "battle_streak": user.battle_streak or 0,
            "longest_battle_streak": user.longest_battle_streak or 0,
            "counted_today": False,
        }

    if last == today - timedelta(days=1):
        user.battle_streak = (user.battle_streak or 0) + 1
    else:
        user.battle_streak = 1

    user.last_battle_date = today
    if user.battle_streak > (user.longest_battle_streak or 0):
        user.longest_battle_streak = user.battle_streak

    return {
        "battle_streak": user.battle_streak,
        "longest_battle_streak": user.longest_battle_streak,
        "counted_today": True,
    }
