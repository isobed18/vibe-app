"""
XP & Level system for Vibe.

XP sources:
  post_created        +10
  rating_received     +score*2  (per rating event)
  matchup_win         +50
  matchup_loss        +10  (participation)
  first_post_week     +25
  new_follower        +5

Level thresholds (cumulative XP):
  Lv 1 →  2 :    100 XP
  Lv 2 →  3 :    250 XP
  Lv 3 →  4 :    500 XP
  Lv 4 →  5 :  1 000 XP
  Lv 5 →  6 :  2 000 XP
  Lv 6 →  7 :  3 500 XP
  Lv 7 →  8 :  5 500 XP
  Lv 8 →  9 :  8 000 XP
  Lv 9 → 10 : 12 000 XP
"""

from sqlalchemy.orm import Session
from user_svc.models.user import User

# XP gain constants
XP_GAINS = {
    "post_created": 10,
    "rating_received": 0,   # dynamic: score * 2
    "matchup_win": 50,
    "matchup_loss": 10,
    "first_post_week": 25,
    "new_follower": 5,
    "season_reward_participation": 50,
    "season_reward_top25": 250,
    "season_reward_top10": 500,
}

# Cumulative XP required to reach each level (index = level)
LEVEL_THRESHOLDS = [
    0,       # placeholder for index 0
    0,       # level 1 starts at 0 XP
    100,     # level 2
    250,     # level 3
    500,     # level 4
    1_000,   # level 5
    2_000,   # level 6
    3_500,   # level 7
    5_500,   # level 8
    8_000,   # level 9
    12_000,  # level 10
]
MAX_LEVEL = len(LEVEL_THRESHOLDS) - 1


def calculate_level(xp: int) -> int:
    """Return the level corresponding to the given total XP."""
    level = 1
    for lvl, threshold in enumerate(LEVEL_THRESHOLDS[1:], start=1):
        if xp >= threshold:
            level = lvl
        else:
            break
    return min(level, MAX_LEVEL)


def xp_to_next_level(xp: int) -> dict:
    """Return XP progress info toward next level."""
    current_level = calculate_level(xp)
    if current_level >= MAX_LEVEL:
        return {
            "current_xp": xp,
            "current_level": current_level,
            "next_level": None,
            "xp_needed": 0,
            "progress_pct": 100.0,
        }
    current_threshold = LEVEL_THRESHOLDS[current_level]
    next_threshold = LEVEL_THRESHOLDS[current_level + 1]
    xp_in_level = xp - current_threshold
    xp_for_level = next_threshold - current_threshold
    progress = round((xp_in_level / xp_for_level) * 100, 1)
    return {
        "current_xp": xp,
        "current_level": current_level,
        "next_level": current_level + 1,
        "xp_needed": next_threshold - xp,
        "progress_pct": progress,
    }


def award_xp(db: Session, user_id: str, amount: int, reason: str, ref_id: str = None) -> User:
    """
    Award XP to a user, recalculate level, and commit.
    Returns the updated User object.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None

    user.xp += amount
    new_level = calculate_level(user.xp)
    leveled_up = new_level > user.level
    user.level = new_level

    db.flush()
    return user, leveled_up
