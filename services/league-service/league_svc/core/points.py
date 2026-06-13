"""
Points and ranking logic for league-service.

ELO-based ranked point system:
  - K-factor by tier: Iron/Bronze=32, Silver/Gold=24, Platinum/Diamond=16
  - actual_score  = avg_rating / 5.0  (normalized star rating, winner's perspective)
  - expected_score = 1 / (1 + 10^((opponent_rp - player_rp) / 400))
  - rp_delta = round(K * (actual_score - expected_score))

This means:
  - 5-star win over a weak opponent → small RP gain (already expected to win)
  - 5-star win over a strong opponent → large RP gain (upset bonus)
  - 1-star "win" → likely loses RP even if technically the higher score
  - 1-star loss → small penalty (already expected to lose)
"""
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from league_svc.config import (
    POINTS, CONTENT_SERVICE_URL, USER_SERVICE_URL,
    FREESTYLE_VIBE, WEEKLY_VIBE_RP_MULT, WEEKLY_VIBE_XP_BONUS, FREESTYLE_RP_MULT,
)
from league_svc.models.league import LeagueMember, MatchupStatus
from league_svc.core.services import award_user

logger = logging.getLogger("league_svc.points")

# XP constants (flat — battles are always meaningful regardless of score)
XP_WIN = 50
XP_LOSS = 10
XP_DRAW = 15

# RP for non-ELO paths (draw)
RP_DRAW = 5

# K-factor by rank tier. Lower K at higher tiers = slower, harder climbing the
# closer you get to the top (you must consistently win well-rated battles).
_K_FACTOR: dict[str, int] = {
    "iron": 32,
    "bronze": 30,
    "silver": 22,
    "gold": 18,
    "platinum": 13,
    "diamond": 10,
}
_DEFAULT_K = 30

# Floor: you always get at least this much RP for winning (even a low-rated win)
RP_WIN_FLOOR = 4
# Ceiling: cap gains to avoid runaway RP from extreme upsets
RP_WIN_CAP = 50
# Losers always lose at least this much even if they had the higher rating
RP_LOSS_FLOOR = -3
RP_LOSS_CAP = -45


def _fetch_post_avg_rating(post_id: str) -> float:
    """Fetch avg_rating for a post from content-service. Falls back to 0.0 on error."""
    try:
        resp = httpx.get(f"{CONTENT_SERVICE_URL}/posts/{post_id}", timeout=5.0)
        if resp.status_code == 200:
            data = resp.json()
            return float(data.get("avg_rating", 0.0))
    except Exception as e:
        logger.warning("Could not reach content-service for post %s: %s", post_id, e)
    return 0.0


def _fetch_user_rank_info(user_id: str) -> dict:
    """Fetch rank_points and rank_tier from user-service. Returns defaults on error."""
    try:
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users",
            params={"ids": user_id},
            timeout=3.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            info = data.get(user_id, {})
            return {
                "rank_points": int(info.get("rank_points", 1000)),
                "rank_tier": info.get("rank_tier", "iron"),
            }
    except Exception as exc:
        logger.warning("_fetch_user_rank_info failed for %s: %s", user_id, exc)
    return {"rank_points": 1000, "rank_tier": "iron"}


def _notify_user(user_id: str, notif_type: str, title: str, body: str, related_id: str = None):
    """Fire-and-forget: create notification + push via user-service."""
    try:
        httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/notify",
            json={
                "type": notif_type,
                "title": title,
                "body": body,
                "related_id": related_id,
                "send_push": True,
            },
            timeout=3.0,
        )
    except Exception as exc:
        logger.warning("_notify_user failed for %s: %s", user_id, exc)


def _elo_rp_delta(
    player_rp: int,
    opponent_rp: int,
    player_tier: str,
    avg_rating: float,
    is_winner: bool,
) -> int:
    """
    Calculate ELO-based RP delta for one player.

    For the winner: actual_score = avg_rating/5 (their normalized star score).
    For the loser:  actual_score = 1 - (winner_avg_rating/5).
    """
    K = _K_FACTOR.get(player_tier, _DEFAULT_K)
    expected = 1.0 / (1.0 + 10 ** ((opponent_rp - player_rp) / 400.0))

    if is_winner:
        actual = max(0.0, min(1.0, avg_rating / 5.0))
        delta = K * (actual - expected)
        return int(max(RP_WIN_FLOOR, min(RP_WIN_CAP, round(delta))))
    else:
        # Loser's actual_score is the complement
        actual = 1.0 - max(0.0, min(1.0, avg_rating / 5.0))
        delta = K * (actual - (1.0 - expected))
        return int(max(RP_LOSS_CAP, min(RP_LOSS_FLOOR, round(delta))))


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


def resolve_matchup(db: Session, matchup):
    """
    Resolve a matchup by fetching avg_rating from content-service.
    Awards ELO-weighted RP and flat XP. Sends push notifications.
    """
    # Fetch avg ratings
    c_score = _fetch_post_avg_rating(matchup.challenger_post_id) if matchup.challenger_post_id else 0.0
    o_score = _fetch_post_avg_rating(matchup.opponent_post_id) if matchup.opponent_post_id else 0.0
    is_custom_battle = matchup.league_id == "CUSTOM_BATTLES"

    # Fetch RP for ELO calculation
    c_info = _fetch_user_rank_info(matchup.challenger_id)
    o_info = _fetch_user_rank_info(matchup.opponent_id)
    c_rp = c_info["rank_points"]
    o_rp = o_info["rank_points"]
    c_tier = c_info["rank_tier"]
    o_tier = o_info["rank_tier"]

    if c_score > o_score:
        winner_id = matchup.challenger_id
        loser_id = matchup.opponent_id
        winner_score = c_score
        winner_rp, winner_tier = c_rp, c_tier
        loser_rp, loser_tier = o_rp, o_tier
    elif o_score > c_score:
        winner_id = matchup.opponent_id
        loser_id = matchup.challenger_id
        winner_score = o_score
        winner_rp, winner_tier = o_rp, o_tier
        loser_rp, loser_tier = c_rp, c_tier
    else:
        # Draw
        matchup.resolved_at = datetime.now(timezone.utc)
        matchup.status = MatchupStatus.resolved
        db.flush()
        if not is_custom_battle:
            award_user(matchup.challenger_id, xp=XP_DRAW, rp=RP_DRAW, reason="matchup_draw")
            award_user(matchup.opponent_id, xp=XP_DRAW, rp=RP_DRAW, reason="matchup_draw")

        _notify_user(
            matchup.challenger_id, "matchup_resolved",
            "Karşılaşma berabere! 🤝",
            f"Her iki oyuncu da {c_score:.1f}★ aldı." + ("" if is_custom_battle else f" +{RP_DRAW} RP kazandın."),
            related_id=matchup.id,
        )
        _notify_user(
            matchup.opponent_id, "matchup_resolved",
            "Karşılaşma berabere! 🤝",
            f"Her iki oyuncu da {o_score:.1f}★ aldı." + ("" if is_custom_battle else f" +{RP_DRAW} RP kazandın."),
            related_id=matchup.id,
        )
        return

    matchup.winner_id = winner_id
    matchup.resolved_at = datetime.now(timezone.utc)
    matchup.status = MatchupStatus.resolved

    # ELO-weighted RP deltas
    winner_rp_delta = _elo_rp_delta(winner_rp, loser_rp, winner_tier, winner_score, is_winner=True)
    loser_rp_delta = _elo_rp_delta(loser_rp, winner_rp, loser_tier, winner_score, is_winner=False)

    # Battle mode: the weekly vibe is the headline ladder (more RP + bonus XP +
    # a special badge); freestyle battles still count but grant muted RP.
    is_weekly = (not is_custom_battle) and bool(matchup.vibe_id) and matchup.vibe_id != FREESTYLE_VIBE
    rp_mult = WEEKLY_VIBE_RP_MULT if is_weekly else FREESTYLE_RP_MULT
    winner_rp_delta = max(RP_WIN_FLOOR, round(winner_rp_delta * rp_mult))
    # Losses are also scaled, but never softened below the floor magnitude.
    loser_rp_delta = min(RP_LOSS_FLOOR, round(loser_rp_delta * rp_mult))
    winner_xp = XP_WIN + (WEEKLY_VIBE_XP_BONUS if is_weekly else 0)
    win_reason = "matchup_win_weekly" if is_weekly else "matchup_win"

    logger.info(
        "Battle resolved (%s): winner=%s (%.1f★) +%dRP, loser=%s %dRP",
        "weekly" if is_weekly else "freestyle",
        winner_id, winner_score, winner_rp_delta, loser_id, loser_rp_delta,
    )

    # Update league member W/L records
    if not is_custom_battle:
        _update_league_member_points(db, winner_id, matchup.league_id, POINTS["matchup_winner"])
    winner_member = db.query(LeagueMember).filter(
        LeagueMember.league_id == matchup.league_id, LeagueMember.user_id == winner_id
    ).first()
    loser_member = db.query(LeagueMember).filter(
        LeagueMember.league_id == matchup.league_id, LeagueMember.user_id == loser_id
    ).first()
    if winner_member:
        winner_member.wins += 1
    if loser_member:
        loser_member.losses += 1

    db.flush()

    # Award XP and ELO-weighted RP via user-service. Custom friend challenges
    # are social only: no XP, RP, streak, or achievement progression.
    if not is_custom_battle:
        award_user(winner_id, xp=winner_xp, rp=winner_rp_delta, reason=win_reason)
        award_user(loser_id, xp=XP_LOSS, rp=loser_rp_delta, reason="matchup_loss")

    # Notifications
    _bonus_note = " (Haftalık Vibe bonusu! ⭐)" if is_weekly else ""
    _notify_user(
        winner_id, "matchup_resolved",
        "Karşılaşmayı kazandın! 🏆",
        f"{winner_score:.1f}★ aldın." + ("" if is_custom_battle else f" +{winner_rp_delta} RP kazandın!{_bonus_note}"),
        related_id=matchup.id,
    )
    _notify_user(
        loser_id, "matchup_resolved",
        "Karşılaşmayı kaybettin 😔",
        "Bu sefer olmadı. Bir sonrakinde başarılar!" if is_custom_battle else f"Bu sefer olmadı. {loser_rp_delta} RP. Bir sonrakinde başarılar!",
        related_id=matchup.id,
    )


def _update_league_member_points(db: Session, user_id: str, league_id: str, delta: int):
    if not league_id:
        return
    member = db.query(LeagueMember).filter(
        LeagueMember.league_id == league_id, LeagueMember.user_id == user_id
    ).first()
    if member:
        member.points += delta


def refresh_league_ranks(db: Session, league_id: str):
    members = (
        db.query(LeagueMember)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )
    for i, m in enumerate(members, start=1):
        m.rank = i
