import asyncio
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from vibe_api.database import get_db
from vibe_api.models.user import User
from vibe_api.models.post import Post
from vibe_api.models.rating import Rating
from vibe_api.models.league import Matchup, MatchupStatus
from vibe_api.schemas.rating import RatingCreate, RatingOut
from vibe_api.core.auth import get_current_user
from vibe_api.core.points import recalculate_post_points
from vibe_api.core.xp import award_xp
from datetime import datetime, timezone

router = APIRouter(prefix="/ratings", tags=["ratings"])


def _is_matchup_opponent(db: Session, rater_id: str, post: Post) -> bool:
    """Returns True if rater is in a matchup against the post author — block to prevent bias."""
    if not post.league_id or not post.vibe_id:
        return False
    return db.query(Matchup).filter(
        Matchup.league_id == post.league_id,
        Matchup.vibe_id == post.vibe_id,
        (
            (Matchup.challenger_id == rater_id) & (Matchup.opponent_id == post.user_id)
        ) | (
            (Matchup.opponent_id == rater_id) & (Matchup.challenger_id == post.user_id)
        ),
    ).first() is not None


@router.post("", response_model=RatingOut, status_code=201)
def rate_post(
    body: RatingCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == body.post_id, Post.is_active == True).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if post.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot rate your own post")

    if _is_matchup_opponent(db, current_user.id, post):
        raise HTTPException(status_code=403, detail="Cannot rate a direct matchup opponent")

    from vibe_api.models.vibe import Vibe
    vibe = db.query(Vibe).filter(Vibe.id == post.vibe_id).first()
    if vibe:
        now = datetime.now(timezone.utc)
        vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
        if now > vibe_end:
            raise HTTPException(status_code=400, detail="Rating window for this vibe has closed")

    existing = db.query(Rating).filter(Rating.rater_id == current_user.id, Rating.post_id == body.post_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Already rated this post")

    rating = Rating(rater_id=current_user.id, post_id=body.post_id, score=body.score)
    db.add(rating)
    db.flush()

    # Recalculate post average
    all_ratings = db.query(Rating).filter(Rating.post_id == body.post_id).all()
    post.avg_rating = sum(r.score for r in all_ratings) / len(all_ratings)
    post.rating_count = len(all_ratings)

    recalculate_post_points(db, post)

    # XP for post author: +score*2
    award_xp(db, post.user_id, body.score * 2, "rating_received", post.id)

    db.commit()
    db.refresh(rating)

    # WebSocket broadcast — non-blocking background task
    matchup = db.query(Matchup).filter(
        Matchup.vibe_id == post.vibe_id,
        Matchup.league_id == post.league_id,
        Matchup.status != MatchupStatus.resolved,
        (
            (Matchup.challenger_id == post.user_id) | (Matchup.opponent_id == post.user_id)
        ),
    ).first() if post.league_id else None

    if matchup:
        from vibe_api.routers.websocket import manager
        event = {
            "type": "rating_update",
            "data": {
                "matchup_id": matchup.id,
                "post_id": post.id,
                "new_avg": round(post.avg_rating, 2),
                "rating_count": int(post.rating_count),
            },
        }
        background_tasks.add_task(manager.broadcast_to_league, post.league_id, event)

    return rating


@router.get("/post/{post_id}", response_model=list[RatingOut])
def get_post_ratings(post_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only the post author can see individual ratings")
    return db.query(Rating).filter(Rating.post_id == post_id).all()
