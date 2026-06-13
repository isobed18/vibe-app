"""
Competitive Rank system for Vibe (separate from XP/level), modeled after
modern MMR ladders (League/Valorant style), simplified to single-match promos.

8 tiers (by cumulative Rank Points):
  Iron        0 –  299
  Bronze    300 –  599
  Silver    600 –  899
  Gold      900 – 1199
  Platinum 1200 – 1499
  Diamond  1500 – 1899
  Master   1900 – 2399
  Grandmaster 2400+

MMR mechanics
-------------
- **Promotion match**: RP never silently crosses a tier boundary. When a gain
  would cross it, RP is held at `threshold - 1` and `promo_active` is set: the
  next ranked match is the user's rank-up match, and matchmaking prefers an
  opponent FROM THE HIGHER TIER (you must beat the tier you're entering).
  Win  → promoted: RP = threshold + PROMO_WIN_BONUS, demotion shield granted.
  Loss → promo failed: RP setback below the boundary (PROMO_FAIL_SETBACK).
- **Demotion shield**: freshly promoted players can't demote for
  SHIELD_GAMES losses — losses floor at the tier threshold while shielded.
- **ELO-weighted deltas** come from league-service (`_elo_rp_delta`); this
  module owns boundary behavior, not the per-match delta size.
"""

from sqlalchemy.orm import Session
from user_svc.models.user import User, RankTier

# RP threshold lower bounds per tier
RANK_THRESHOLDS: dict[str, int] = {
    "iron": 0,
    "bronze": 300,
    "silver": 600,
    "gold": 900,
    "platinum": 1_200,
    "diamond": 1_500,
    "master": 1_900,
    "grandmaster": 2_400,
}

TIER_ORDER = ["iron", "bronze", "silver", "gold", "platinum", "diamond", "master", "grandmaster"]

# Legacy flat deltas (league-service normally sends ELO-weighted ones).
RP_WIN_SAME = 25
RP_WIN_HIGHER = 35
RP_LOSS = -10
RP_DRAW = 5

PROMO_WIN_BONUS = 20      # RP above the threshold after winning the promo
PROMO_FAIL_SETBACK = 40   # RP below the threshold after losing the promo
SHIELD_GAMES = 3          # demotion-protected losses after a promotion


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


def next_tier_info(rank_points: int) -> dict:
    """Progress toward the next tier (None fields at Grandmaster)."""
    tier = get_rank_tier(rank_points)
    idx = _tier_index(tier)
    if idx >= len(TIER_ORDER) - 1:
        return {"next_tier": None, "next_tier_rp": None, "rp_to_next": None}
    next_tier = TIER_ORDER[idx + 1]
    threshold = RANK_THRESHOLDS[next_tier]
    return {"next_tier": next_tier, "next_tier_rp": threshold,
            "rp_to_next": max(0, threshold - rank_points)}


def _tier_value(user: User) -> str:
    return user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier


def award_rank_points(db: Session, user_id: str, delta: int) -> tuple[User | None, dict]:
    """
    Apply an RP delta with MMR boundary mechanics.

    Returns (user, events) where events ⊆ {
      "promo_started": next_tier,    # boundary reached → rank-up match armed
      "promoted": new_tier,          # promo match won
      "promo_failed": tier,          # promo match lost
      "demoted": new_tier,           # dropped below the tier floor
      "shielded": remaining,         # demotion shield absorbed the drop
    }
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None, {}

    events: dict = {}
    old_tier = _tier_value(user)
    old_idx = _tier_index(old_tier)
    floor = RANK_THRESHOLDS[old_tier]

    if delta >= 0:
        if user.promo_active and delta > 0:
            # Promo match WON → promote into the next tier.
            next_t = TIER_ORDER[min(old_idx + 1, len(TIER_ORDER) - 1)]
            user.rank_points = RANK_THRESHOLDS[next_t] + PROMO_WIN_BONUS
            user.promo_active = False
            user.rank_shield = SHIELD_GAMES
            events["promoted"] = next_t
        else:
            new_points = user.rank_points + delta
            info = next_tier_info(user.rank_points)
            if info["next_tier_rp"] is not None and new_points >= info["next_tier_rp"]:
                # Hold at the boundary and arm the rank-up match.
                user.rank_points = info["next_tier_rp"] - 1
                if not user.promo_active:
                    user.promo_active = True
                    events["promo_started"] = info["next_tier"]
            else:
                user.rank_points = new_points
    else:
        if user.promo_active:
            # Promo match LOST → setback below the boundary.
            info = next_tier_info(user.rank_points)
            boundary = info["next_tier_rp"] or (user.rank_points + 1)
            user.rank_points = max(floor, boundary - PROMO_FAIL_SETBACK, user.rank_points + delta)
            user.promo_active = False
            events["promo_failed"] = old_tier
        elif (user.rank_shield or 0) > 0 and user.rank_points + delta < floor:
            # Demotion shield absorbs the part of the loss below the floor.
            user.rank_points = floor
            user.rank_shield = (user.rank_shield or 0) - 1
            events["shielded"] = user.rank_shield
        else:
            user.rank_points = max(0, user.rank_points + delta)

    new_tier = get_rank_tier(user.rank_points)
    if _tier_index(new_tier) < old_idx:
        events["demoted"] = new_tier
    user.rank_tier = RankTier(new_tier)
    db.flush()
    return user, events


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
    winner_tier_idx = _tier_index(_tier_value(winner))
    loser_tier_idx = _tier_index(_tier_value(loser))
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
    current_idx = _tier_index(_tier_value(user))
    if current_idx < len(TIER_ORDER) - 1:
        new_tier = TIER_ORDER[current_idx + 1]
        user.rank_tier = RankTier(new_tier)
        # Also bump rank_points to the floor of the new tier
        user.rank_points = max(user.rank_points, RANK_THRESHOLDS[new_tier])
        user.promo_active = False
        user.rank_shield = SHIELD_GAMES
    db.flush()
    return user
