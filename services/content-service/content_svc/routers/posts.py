from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime, timezone
from content_svc.database import get_db
from content_svc.models.post import Post, PostVisibility
from content_svc.models.vibe import Vibe
from content_svc.models.rating import Rating
from content_svc.schemas.post import PostOut, PostFeedPage
from content_svc.core.auth import get_current_user_id
from content_svc.services.storage import save_video, save_image

router = APIRouter(prefix="/posts", tags=["posts"])


def _build_post_out(post: Post, db: Session, current_user_id: str) -> PostOut:
    user_rating = db.query(Rating).filter(
        Rating.post_id == post.id, Rating.rater_id == current_user_id
    ).first()
    return PostOut(
        id=post.id,
        user_id=post.user_id,
        # NOTE: username and avatar_url are cross-service data from user-service.
        # In microservice version we return placeholder values.
        # TODO: fetch user profile from USER_SERVICE_URL for enriched data.
        username=post.user_id,
        avatar_url=None,
        league_id=post.league_id,
        vibe_id=post.vibe_id,
        vibe_prompt=post.vibe.prompt_text if post.vibe else "",
        vibe_emoji=post.vibe.emoji if post.vibe else None,
        video_url=post.video_url,
        thumbnail_url=post.thumbnail_url,
        caption=post.caption,
        visibility=post.visibility,
        avg_rating=post.avg_rating,
        rating_count=int(post.rating_count),
        vibe_match_score=post.vibe_match_score,
        created_at=post.created_at,
        user_rating=user_rating.score if user_rating else None,
    )


@router.post("", response_model=PostOut, status_code=201)
async def create_post(
    vibe_id: str = Form(...),
    league_id: Optional[str] = Form(None),
    caption: Optional[str] = Form(None),
    visibility: PostVisibility = Form(PostVisibility.public),
    video: UploadFile = File(...),
    thumbnail: Optional[UploadFile] = File(None),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    vibe = db.query(Vibe).filter(Vibe.id == vibe_id).first()
    if not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")

    now = datetime.now(timezone.utc)
    vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
    if now > vibe_end:
        raise HTTPException(status_code=400, detail="Submission window for this vibe has closed")

    existing = db.query(Post).filter(Post.user_id == current_user_id, Post.vibe_id == vibe_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="You already submitted for this vibe")

    if league_id:
        # NOTE: League membership check belongs to league-service.
        # TODO: validate league membership via HTTP call to LEAGUE_SERVICE_URL.
        pass

    video_url = await save_video(video)
    thumbnail_url = await save_image(thumbnail) if thumbnail else None

    post = Post(
        user_id=current_user_id,
        league_id=league_id,
        vibe_id=vibe_id,
        video_url=video_url,
        thumbnail_url=thumbnail_url,
        caption=caption,
        visibility=visibility,
    )
    db.add(post)
    db.flush()

    # NOTE: XP award for post creation belongs to user-service.
    # TODO: fire-and-forget HTTP call to USER_SERVICE_URL to award XP.

    db.commit()
    db.refresh(post)
    return _build_post_out(post, db, current_user_id)


@router.get("/feed", response_model=PostFeedPage)
def get_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    vibe_id: Optional[str] = Query(None),
    league_id: Optional[str] = Query(None),
    following: bool = Query(False),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    q = db.query(Post).filter(Post.is_active.is_(True))

    if following:
        # TODO: fetch followed user IDs from USER_SERVICE_URL.
        # Follows data lives in user-service. For now, return empty feed for this filter.
        return PostFeedPage(posts=[], total=0, page=page, has_more=False)
    elif league_id:
        # NOTE: league membership check belongs to league-service.
        # TODO: validate membership via HTTP call to LEAGUE_SERVICE_URL.
        q = q.filter(Post.league_id == league_id)
    else:
        # NOTE: In microservice version we cannot query league memberships locally.
        # TODO: fetch user's league_ids from LEAGUE_SERVICE_URL and filter accordingly.
        # For now, show only public posts in the global feed.
        q = q.filter(Post.visibility == PostVisibility.public)

    if vibe_id:
        q = q.filter(Post.vibe_id == vibe_id)

    # exclude own posts from rating feed
    q = q.filter(Post.user_id != current_user_id)

    # exclude already-rated posts
    rated_post_ids = [r.post_id for r in db.query(Rating).filter(Rating.rater_id == current_user_id).all()]
    if rated_post_ids:
        q = q.filter(Post.id.notin_(rated_post_ids))

    total = q.count()
    posts = q.order_by(Post.created_at.desc()).offset((page - 1) * limit).limit(limit).all()

    return PostFeedPage(
        posts=[_build_post_out(p, db, current_user_id) for p in posts],
        total=total,
        page=page,
        has_more=(page * limit) < total,
    )


@router.get("/mine", response_model=List[PostOut])
def my_posts(
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    posts = db.query(Post).filter(Post.user_id == current_user_id, Post.is_active.is_(True)).order_by(Post.created_at.desc()).all()
    return [_build_post_out(p, db, current_user_id) for p in posts]


@router.get("/{post_id}", response_model=PostOut)
def get_post(post_id: str, current_user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return _build_post_out(post, db, current_user_id)


@router.patch("/{post_id}/visibility", response_model=PostOut)
def toggle_visibility(
    post_id: str,
    visibility: PostVisibility = Query(...),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not your post")
    post.visibility = visibility
    db.commit()
    db.refresh(post)
    return _build_post_out(post, db, current_user_id)


@router.delete("/{post_id}", status_code=204)
def delete_post(post_id: str, current_user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user_id:
        # NOTE: admin check requires querying user-service. Skipped for now.
        # TODO: verify admin role via JWT claims or USER_SERVICE_URL call.
        raise HTTPException(status_code=403, detail="Not authorized")
    post.is_active = False
    db.commit()
