from datetime import datetime, timezone
from sqlalchemy.orm import Session
from vibe_api.config import POINTS
from vibe_api.models.points import PointsLedger
from vibe_api.models.user import User
from vibe_api.models.league import LeagueMember


def award_points(db: Session, user_id: str, delta: int, reason: str, ref_id: str = None):
    entry = PointsLedger(user_id=user_id, delta=delta, reason=reason, ref_id=ref_id)
    db.add(entry)
    db.query(User).filter(User.id == user_id).update({"total_points": User.total_points + delta})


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


def recalculate_post_points(db: Session, post):
    from vibe_api.models.vibe import Vibe
    vibe = db.query(Vibe).filter(Vibe.id == post.vibe_id).first()
    if not vibe:
        return

    breakdown = calculate_post_points(
        avg_rating=post.avg_rating,
        rating_count=int(post.rating_count),
        is_public=post.visibility == "public",
        created_at=post.created_at.replace(tzinfo=timezone.utc) if post.created_at.tzinfo is None else post.created_at,
        vibe_end=vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at,
    )

    existing = db.query(PointsLedger).filter(
        PointsLedger.ref_id == post.id,
        PointsLedger.reason == "post_rating",
    ).first()

    if existing:
        delta_diff = breakdown["total"] - existing.delta
        existing.delta = breakdown["total"]
        db.query(User).filter(User.id == post.user_id).update(
            {"total_points": User.total_points + delta_diff}
        )
        _update_league_member_points(db, post.user_id, post.league_id, delta_diff)
    else:
        award_points(db, post.user_id, breakdown["total"], "post_rating", post.id)
        _update_league_member_points(db, post.user_id, post.league_id, breakdown["total"])


def resolve_matchup(db: Session, matchup):
    from vibe_api.models.post import Post
    from vibe_api.models.league import MatchupStatus
    from vibe_api.core.xp import award_xp, XP_GAINS
    from vibe_api.core.rank import resolve_battle_rank
    from vibe_api.core.notifications import notify_matchup_resolved

    # Prefer explicit post refs; fall back to lookup by user+vibe
    if matchup.challenger_post_id:
        challenger_post = db.query(Post).filter(Post.id == matchup.challenger_post_id).first()
    else:
        challenger_post = db.query(Post).filter(
            Post.user_id == matchup.challenger_id, Post.vibe_id == matchup.vibe_id, Post.is_active == True
        ).first()

    if matchup.opponent_post_id:
        opponent_post = db.query(Post).filter(Post.id == matchup.opponent_post_id).first()
    else:
        opponent_post = db.query(Post).filter(
            Post.user_id == matchup.opponent_id, Post.vibe_id == matchup.vibe_id, Post.is_active == True
        ).first()

    # Sync post refs onto the matchup
    if challenger_post and not matchup.challenger_post_id:
        matchup.challenger_post_id = challenger_post.id
    if opponent_post and not matchup.opponent_post_id:
        matchup.opponent_post_id = opponent_post.id

    c_score = challenger_post.avg_rating if challenger_post else 0
    o_score = opponent_post.avg_rating if opponent_post else 0

    if c_score > o_score:
        winner_id = matchup.challenger_id
        loser_id = matchup.opponent_id
    elif o_score > c_score:
        winner_id = matchup.opponent_id
        loser_id = matchup.challenger_id
    else:
        # Draw
        matchup.resolved_at = datetime.now(timezone.utc)
        matchup.status = MatchupStatus.resolved
        # XP for both (participation)
        award_xp(db, matchup.challenger_id, XP_GAINS["matchup_loss"], "matchup_draw", matchup.id)
        award_xp(db, matchup.opponent_id, XP_GAINS["matchup_loss"], "matchup_draw", matchup.id)
        resolve_battle_rank(db, matchup)
        notify_matchup_resolved(db, matchup, winner_id=None)
        db.flush()
        return

    matchup.winner_id = winner_id
    matchup.resolved_at = datetime.now(timezone.utc)
    matchup.status = MatchupStatus.resolved

    # Points
    award_points(db, winner_id, POINTS["matchup_winner"], "matchup_win", matchup.id)
    _update_league_member_points(db, winner_id, matchup.league_id, POINTS["matchup_winner"])

    # XP
    award_xp(db, winner_id, XP_GAINS["matchup_win"], "matchup_win", matchup.id)
    award_xp(db, loser_id, XP_GAINS["matchup_loss"], "matchup_loss", matchup.id)

    # Rank points
    resolve_battle_rank(db, matchup)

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

    # Notifications
    notify_matchup_resolved(db, matchup, winner_id=winner_id)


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
