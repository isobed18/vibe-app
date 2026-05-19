from datetime import datetime, timezone
from sqlalchemy.orm import Session
from league_svc.config import POINTS, CONTENT_SERVICE_URL
from league_svc.models.league import LeagueMember, MatchupStatus
from league_svc.core.services import award_user

import httpx
import logging

logger = logging.getLogger("league_svc.points")

# XP / RP constants for matchup outcomes
XP_WIN = 50
XP_LOSS = 10
XP_DRAW = 15
RP_WIN = 25
RP_LOSS = -10
RP_DRAW = 5


def _fetch_post_avg_rating(post_id: str) -> float:
    """Fetch avg_rating for a post from content-service. Falls back to 0.0 on error."""
    try:
        resp = httpx.get(f"{CONTENT_SERVICE_URL}/posts/{post_id}", timeout=5.0)
        if resp.status_code == 200:
            data = resp.json()
            return float(data.get("avg_rating", 0.0))
    except Exception as e:
        logger.warning(f"Could not reach content-service for post {post_id}: {e}")
    return 0.0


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
    Awards points to LeagueMember records.
    TODO: award XP to winner/loser via user-service HTTP endpoint.
    TODO: send rank point updates to user-service HTTP endpoint.
    """
    # Get avg ratings from content-service
    if matchup.challenger_post_id:
        c_score = _fetch_post_avg_rating(matchup.challenger_post_id)
    else:
        c_score = 0.0

    if matchup.opponent_post_id:
        o_score = _fetch_post_avg_rating(matchup.opponent_post_id)
    else:
        o_score = 0.0

    if c_score > o_score:
        winner_id = matchup.challenger_id
        loser_id = matchup.opponent_id
    elif o_score > c_score:
        winner_id = matchup.opponent_id
        loser_id = matchup.challenger_id
    else:
        # Draw — both get small XP and RP
        matchup.resolved_at = datetime.now(timezone.utc)
        matchup.status = MatchupStatus.resolved
        db.flush()
        # Award draw XP/RP via user-service (fire-and-forget, don't block DB commit)
        award_user(matchup.challenger_id, xp=XP_DRAW, rp=RP_DRAW, reason="matchup_draw")
        award_user(matchup.opponent_id, xp=XP_DRAW, rp=RP_DRAW, reason="matchup_draw")
        return

    matchup.winner_id = winner_id
    matchup.resolved_at = datetime.now(timezone.utc)
    matchup.status = MatchupStatus.resolved

    # Award league member points
    _update_league_member_points(db, winner_id, matchup.league_id, POINTS["matchup_winner"])

    # W/L records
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

    # Award XP and RP via user-service (after DB flush so league state is consistent)
    award_user(winner_id, xp=XP_WIN, rp=RP_WIN, reason="matchup_win")
    award_user(loser_id, xp=XP_LOSS, rp=RP_LOSS, reason="matchup_loss")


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
