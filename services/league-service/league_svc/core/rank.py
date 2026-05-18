"""
Competitive Rank system constants for league-service.

Since User model lives in user-service, rank point writes are NOT done here.
Callers should POST rank point deltas to user-service HTTP endpoints.

Rank tiers (by cumulative Rank Points):
  Iron:     0   - 399 RP
  Bronze:   400 - 799 RP
  Silver:   800 - 1 199 RP
  Gold:    1 200 - 1 599 RP
  Platinum:1 600 - 1 999 RP
  Diamond: 2 000+ RP
"""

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
