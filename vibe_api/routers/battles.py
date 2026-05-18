"""
Battle feed endpoints.
A "battle" is a Matchup that has at least one post attached.
The battle feed shows head-to-head matchup cards where both posts
can be rated side-by-side.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timezone

from vibe_api.database import get_db
from vibe_api.core.auth import get_current_user
from vibe_api.models.user import User
from vibe_api.models.league import Matchup, MatchupStatus, LeagueMember
from vibe_api.models.post import Post, PostVisibility
from vibe_api.models.rating import Rating
from vibe_api.models.vibe import Vibe
from vibe_api.schemas.battle import BattleOut, BattleListOut

router = APIRouter(prefix="", tags=["battles"])


def _build_battle_out(matchup: Matchup, db: Session, current_user_id: str) -> dict:
    """Build a BattleOut dict from a Matchup."""
    def post_data(post: Optional[Post]) -> Optional[dict]:
        if not post:
            return None
        user_rating = db.query(Rating).filter(
            Rating.post_id == post.id,
            Rating.rater_id == current_user_id,
        ).first()
        return {
            "id": post.id,
            "user_id": post.user_id,
            "username": post.author.username,
            "avatar_url": post.author.avatar_url,
            "video_url": post.video_url,
            "thumbnail_url": post.thumbnail_url,
            "caption": post.caption,
            "avg_rating": post.avg_rating,
            "rating_count": int(post.rating_count),
            "vibe_match_score": post.vibe_match_score,
            "created_at": post.created_at,
            "user_rating": user_rating.score if user_rating else None,
        }

    # Resolve posts — prefer explicit refs, fall back to lookup
    c_post = matchup.challenger_post
    if not c_post:
        c_post = db.query(Post).filter(
            Post.user_id == matchup.challenger_id,
            Post.vibe_id == matchup.vibe_id,
            Post.is_active == True,
        ).first()

    o_post = matchup.opponent_post
    if not o_post:
        o_post = db.query(Post).filter(
            Post.user_id == matchup.opponent_id,
            Post.vibe_id == matchup.vibe_id,
            Post.is_active == True,
        ).first()

    vibe = matchup.vibe
    status_val = matchup.status.value if hasattr(matchup.status, 'value') else matchup.status

    return {
        "matchup_id": matchup.id,
        "league_id": matchup.league_id,
        "league_name": matchup.league.name if matchup.league else None,
        "vibe_id": matchup.vibe_id,
        "vibe_prompt": vibe.prompt_text if vibe else None,
        "vibe_emoji": vibe.emoji if vibe else None,
        "status": status_val,
        "challenger_post": post_data(c_post),
        "opponent_post": post_data(o_post),
        "winner_id": matchup.winner_id,
        "created_at": matchup.created_at,
        "resolved_at": matchup.resolved_at,
    }


@router.get("/feed/battles", response_model=List[dict])
def battle_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=30),
    league_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns active/pending matchups (with at least one post) from the user's leagues.
    These are shown as side-by-side battle cards in the battle feed.
    """
    # Get user's leagues
    my_league_ids = [
        m.league_id for m in db.query(LeagueMember).filter(
            LeagueMember.user_id == current_user.id
        ).all()
    ]
    if not my_league_ids:
        return []

    q = db.query(Matchup).filter(
        Matchup.league_id.in_(my_league_ids),
        Matchup.status != MatchupStatus.resolved,
    )
    if league_id:
        q = q.filter(Matchup.league_id == league_id)

    matchups = q.order_by(Matchup.created_at.desc()).offset((page - 1) * limit).limit(limit).all()

    battles = []
    for m in matchups:
        # Only include matchups where at least one post exists
        has_post = (
            m.challenger_post_id or
            m.opponent_post_id or
            db.query(Post).filter(
                Post.user_id.in_([m.challenger_id, m.opponent_id]),
                Post.vibe_id == m.vibe_id,
                Post.is_active == True,
            ).first()
        )
        if has_post:
            battles.append(_build_battle_out(m, db, current_user.id))

    return battles


@router.get("/battles/active", response_model=List[dict])
def active_battles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """All non-resolved matchups from the user's leagues."""
    my_league_ids = [
        m.league_id for m in db.query(LeagueMember).filter(
            LeagueMember.user_id == current_user.id
        ).all()
    ]
    if not my_league_ids:
        return []

    matchups = db.query(Matchup).filter(
        Matchup.league_id.in_(my_league_ids),
        Matchup.status != MatchupStatus.resolved,
    ).order_by(Matchup.created_at.desc()).all()

    return [_build_battle_out(m, db, current_user.id) for m in matchups]


@router.get("/battles/{matchup_id}", response_model=dict)
def get_battle(
    matchup_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Single battle detail — both posts + ratings."""
    matchup = db.query(Matchup).filter(Matchup.id == matchup_id).first()
    if not matchup:
        raise HTTPException(404, "Battle bulunamadı")

    # Must be league member
    is_member = db.query(LeagueMember).filter(
        LeagueMember.league_id == matchup.league_id,
        LeagueMember.user_id == current_user.id,
    ).first()
    if not is_member and not current_user.is_admin:
        raise HTTPException(403, "Bu battle'a erişim izniniz yok")

    return _build_battle_out(matchup, db, current_user.id)
