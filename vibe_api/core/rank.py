"""
Competitive Rank system for Vibe (separate from XP/level).

Rank tiers (by cumulative Rank Points):
  Iron:     0   – 399 RP
  Bronze:   400 – 799 RP
  Silver:   800 – 1 199 RP
  Gold:    1 200 – 1 599 RP
  Platinum:1 600 – 1 999 RP
  Diamond: 2 000+ RP

RP changes per battle:
  Win vs same-tier:   +25 RP
  Win vs higher-tier: +35 RP
  Loss:               -10 RP  (floor 0)
  Draw:                +5 RP
"""

from sqlalchemy.orm import Session
from vibe_api.models.user import User, RankTier

# RP threshold lower bounds per tier
RANK_THRESHOLDS: dict[str, int] = {
    "iron": 0,
    "bronze": 400,
    "silver": 800,
    "gold": 1_200,
    "platinum": 1_600,
    "diamond": 2_000,
}

TIER_ORDER = ["iron", "bronze", "silver", "gold", "platinum", "diamond"]

# RP changes
RP_WIN_SAME = 25
RP_WIN_HIGHER = 35
RP_LOSS = -10
RP_DRAW = 5


def get_rank_tier(rank_points: int) -> str:
    """Return the rank tier string for a given RP total."""
    tier = "iron"
    for t in TIER_ORDER:
        if rank_points >= RANK_THRESHOLDS[t]:
            tier = t
    return tier


def _tier_index(tier: str) -> int:
    try:
        return TIER_ORDER.index(tier)
    except ValueError:
        return 0


def award_rank_points(db: Session, user_id: str, delta: int) -> User:
    """
    Change a user's rank_points by delta (can be negative, floor 0).
    Updates rank_tier automatically.
    Returns updated User.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None
    user.rank_points = max(0, user.rank_points + delta)
    new_tier = get_rank_tier(user.rank_points)
    user.rank_tier = RankTier(new_tier)
    db.flush()
    return user


def resolve_battle_rank(db: Session, matchup) -> dict:
    """
    Called after a matchup is resolved.
    Awards/deducts RP for winner/loser/draw.
    Returns a dict with rp_changes for both players.
    """
    challenger_id = matchup.challenger_id
    opponent_id = matchup.opponent_id
    winner_id = matchup.winner_id

    challenger = db.query(User).filter(User.id == challenger_id).first()
    opponent = db.query(User).filter(User.id == opponent_id).first()

    if not challenger or not opponent:
        return {}

    if winner_id is None:
        # Draw
        award_rank_points(db, challenger_id, RP_DRAW)
        award_rank_points(db, opponent_id, RP_DRAW)
        return {"challenger_rp": RP_DRAW, "opponent_rp": RP_DRAW, "result": "draw"}

    loser_id = opponent_id if winner_id == challenger_id else challenger_id
    winner = challenger if winner_id == challenger_id else opponent
    loser = opponent if winner_id == challenger_id else challenger

    # Check if winner beat a higher-tier opponent
    winner_tier_idx = _tier_index(winner.rank_tier.value if hasattr(winner.rank_tier, 'value') else winner.rank_tier)
    loser_tier_idx = _tier_index(loser.rank_tier.value if hasattr(loser.rank_tier, 'value') else loser.rank_tier)
    rp_win = RP_WIN_HIGHER if loser_tier_idx > winner_tier_idx else RP_WIN_SAME

    award_rank_points(db, winner_id, rp_win)
    award_rank_points(db, loser_id, RP_LOSS)

    return {
        "winner_rp": rp_win,
        "loser_rp": RP_LOSS,
        "result": "win",
        "winner_id": winner_id,
    }


def promote_rank_tier(db: Session, user_id: str) -> User:
    """Force-promote a user one rank tier up (for season rewards)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None
    current_idx = _tier_index(user.rank_tier.value if hasattr(user.rank_tier, 'value') else user.rank_tier)
    if current_idx < len(TIER_ORDER) - 1:
        new_tier = TIER_ORDER[current_idx + 1]
        user.rank_tier = RankTier(new_tier)
        # Also bump rank_points to the floor of the new tier
        user.rank_points = max(user.rank_points, RANK_THRESHOLDS[new_tier])
    db.flush()
    return user
