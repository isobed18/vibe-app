from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from content_svc.database import get_db
from content_svc.models.post import Post
from content_svc.models.rating import Rating
from content_svc.models.vibe import Vibe
from content_svc.schemas.rating import RatingCreate, RatingOut
from content_svc.core.auth import get_current_user_id
from content_svc.core.points import recalculate_post_points
from content_svc.core.services import award_xp, notify_post_interaction
from content_svc.core.economy import rating_received_xp, RATING_GIVEN_XP
from datetime import datetime, timezone

router = APIRouter(prefix="/ratings", tags=["ratings"])


@router.post("", response_model=RatingOut, status_code=201)
def rate_post(
    body: RatingCreate,
    background_tasks: BackgroundTasks,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == body.post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if post.user_id == current_user_id:
        raise HTTPException(status_code=400, detail="Cannot rate your own post")

    # NOTE: matchup opponent check requires querying league-service.
    # TODO: validate via HTTP call to LEAGUE_SERVICE_URL to check if rater is in a matchup against post author.

    vibe = db.query(Vibe).filter(Vibe.id == post.vibe_id).first()
    if vibe:
        now = datetime.now(timezone.utc)
        vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
        if now > vibe_end:
            raise HTTPException(status_code=400, detail="Rating window for this vibe has closed")

    existing = db.query(Rating).filter(Rating.rater_id == current_user_id, Rating.post_id == body.post_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Already rated this post")

    rating = Rating(rater_id=current_user_id, post_id=body.post_id, score=body.score)
    db.add(rating)
    db.flush()

    # Recalculate post average
    all_ratings = db.query(Rating).filter(Rating.post_id == body.post_id).all()
    post.avg_rating = sum(r.score for r in all_ratings) / len(all_ratings)
    post.rating_count = len(all_ratings)

    recalculate_post_points(db, post)

    db.commit()
    db.refresh(rating)

    owner_id = post.user_id
    # XP only (no RP) — ratings feed level progression, not the rank ladder.
    # Owner earns score-scaled XP for the rating they received (capped); the
    # rater earns a small XP for participating (anti-spam small). Both run in
    # the background so the rater's request returns immediately, and both flow
    # through user-service's achievement evaluation.
    background_tasks.add_task(
        award_xp, owner_id, rating_received_xp(body.score), "rating_received"
    )
    background_tasks.add_task(
        award_xp, current_user_id, RATING_GIVEN_XP, "rating_given"
    )
    # And let the owner know their outfit was rated.
    background_tasks.add_task(
        notify_post_interaction, current_user_id, owner_id, body.post_id, "rating"
    )

    return rating


@router.get("/post/{post_id}", response_model=list[RatingOut])
def get_post_ratings(post_id: str, current_user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user_id:
        # NOTE: admin check requires querying user-service.
        # TODO: verify admin role via JWT claims or USER_SERVICE_URL call.
        raise HTTPException(status_code=403, detail="Only the post author can see individual ratings")
    return db.query(Rating).filter(Rating.post_id == post_id).all()
