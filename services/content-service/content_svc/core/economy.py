"""
XP economy — content-side engagement rewards.

Design rule: **XP (level) and RP (rank) are two separate progressions.**
Everything in this module grants XP only (level/profile progression). Rank
Points are awarded *exclusively* by league-service for ranked battles. Nothing
here ever touches RP — award_xp() always sends rp=0.

XP is the "engagement/dopamine" currency: you earn it for showing up, posting,
and interacting. Rank is the "skill/competition" currency: you earn it only by
winning battles. Keeping them decoupled means casual users still feel progress
(level up) without inflating the competitive ladder.

Amounts are deliberately small for cheap actions and larger for actions that
require real effort or that someone else valued (receiving engagement > giving).
"""
from __future__ import annotations

# ── Receiving engagement (someone valued your outfit) ────────────────────────
LIKE_RECEIVED_XP = 2          # someone liked your post
COMMENT_RECEIVED_XP = 3       # someone commented on your post

# ── Giving engagement (participating keeps the ecosystem alive) ──────────────
RATING_GIVEN_XP = 1           # you rated someone else's post (small, anti-spam)

# Ratings received scale with the score, but are capped so a single 5★ rating
# can't out-earn real milestones. score ∈ [1,5] → 2..10 XP.
RATING_RECEIVED_PER_POINT = 2
RATING_RECEIVED_CAP = 10


def rating_received_xp(score: int) -> int:
    """XP the post owner earns for a rating of `score` stars."""
    return min(RATING_RECEIVED_CAP, max(0, int(score)) * RATING_RECEIVED_PER_POINT)
