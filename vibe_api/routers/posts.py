from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime, timezone
from vibe_api.database import get_db
from vibe_api.models.user import User
from vibe_api.models.post import Post, PostVisibility
from vibe_api.models.vibe import Vibe
from vibe_api.models.rating import Rating
from vibe_api.models.league import LeagueMember
from vibe_api.models.follow import UserFollow
from vibe_api.schemas.post import PostOut, PostFeedPage
from vibe_api.core.auth import get_current_user
from vibe_api.core.xp import award_xp, XP_GAINS
from vibe_api.services.storage import save_video, save_image

router = APIRouter(prefix="/posts", tags=["posts"])


def _build_post_out(post: Post, db: Session, current_user_id: str) -> PostOut:
    user_rating = db.query(Rating).filter(
        Rating.post_id == post.id, Rating.rater_id == current_user_id
    ).first()
    return PostOut(
        id=post.id,
        user_id=post.user_id,
        username=post.author.username,
        avatar_url=post.author.avatar_url,
        league_id=post.league_id,
        vibe_id=post.vibe_id,
        vibe_prompt=post.vibe.prompt_text,
        vibe_emoji=post.vibe.emoji,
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    vibe = db.query(Vibe).filter(Vibe.id == vibe_id).first()
    if not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")

    now = datetime.now(timezone.utc)
    vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
    if now > vibe_end:
        raise HTTPException(status_code=400, detail="Submission window for this vibe has closed")

    existing = db.query(Post).filter(Post.user_id == current_user.id, Post.vibe_id == vibe_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="You already submitted for this vibe")

    if league_id:
        is_member = db.query(LeagueMember).filter(
            LeagueMember.league_id == league_id, LeagueMember.user_id == current_user.id
        ).first()
        if not is_member:
            raise HTTPException(status_code=403, detail="You are not a member of this league")

    video_url = await save_video(video)
    thumbnail_url = await save_image(thumbnail) if thumbnail else None

    post = Post(
        user_id=current_user.id,
        league_id=league_id,
        vibe_id=vibe_id,
        video_url=video_url,
        thumbnail_url=thumbnail_url,
        caption=caption,
        visibility=visibility,
    )
    db.add(post)
    db.flush()

    # XP: post oluşturma
    award_xp(db, current_user.id, XP_GAINS["post_created"], "post_created", post.id)

    # XP: haftanın ilk postu kontrolü
    week_posts = db.query(Post).filter(
        Post.user_id == current_user.id,
        Post.vibe_id == vibe_id,
        Post.is_active == True,
        Post.id != post.id,
    ).count()
    if week_posts == 0:
        award_xp(db, current_user.id, XP_GAINS["first_post_week"], "first_post_week", post.id)

    db.commit()
    db.refresh(post)
    return _build_post_out(post, db, current_user.id)


@router.get("/feed", response_model=PostFeedPage)
def get_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    vibe_id: Optional[str] = Query(None),
    league_id: Optional[str] = Query(None),
    following: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Post).filter(Post.is_active == True)

    if following:
        # "Takip Edilenler" feed — posts by users the current user follows
        followed_ids = [
            r[0] for r in db.query(UserFollow.following_id).filter(
                UserFollow.follower_id == current_user.id
            ).all()
        ]
        if not followed_ids:
            return PostFeedPage(posts=[], total=0, page=page, has_more=False)
        q = q.filter(Post.user_id.in_(followed_ids))
        # Show public posts from followed users (not rated yet)
        q = q.filter(Post.visibility == PostVisibility.public)
    elif league_id:
        member = db.query(LeagueMember).filter(
            LeagueMember.league_id == league_id, LeagueMember.user_id == current_user.id
        ).first()
        if not member:
            raise HTTPException(status_code=403, detail="Not a member of this league")
        q = q.filter(Post.league_id == league_id)
    else:
        my_league_ids = [m.league_id for m in db.query(LeagueMember).filter(LeagueMember.user_id == current_user.id).all()]
        q = q.filter(
            (Post.visibility == PostVisibility.public) |
            (Post.league_id.in_(my_league_ids))
        )

    if vibe_id:
        q = q.filter(Post.vibe_id == vibe_id)

    # exclude own posts from rating feed
    q = q.filter(Post.user_id != current_user.id)

    # exclude already-rated posts
    rated_post_ids = [r.post_id for r in db.query(Rating).filter(Rating.rater_id == current_user.id).all()]
    if rated_post_ids:
        q = q.filter(Post.id.notin_(rated_post_ids))

    total = q.count()
    posts = q.order_by(Post.created_at.desc()).offset((page - 1) * limit).limit(limit).all()

    return PostFeedPage(
        posts=[_build_post_out(p, db, current_user.id) for p in posts],
        total=total,
        page=page,
        has_more=(page * limit) < total,
    )


@router.get("/mine", response_model=List[PostOut])
def my_posts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    posts = db.query(Post).filter(Post.user_id == current_user.id, Post.is_active == True).order_by(Post.created_at.desc()).all()
    return [_build_post_out(p, db, current_user.id) for p in posts]


@router.get("/{post_id}", response_model=PostOut)
def get_post(post_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id, Post.is_active == True).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return _build_post_out(post, db, current_user.id)


@router.patch("/{post_id}/visibility", response_model=PostOut)
def toggle_visibility(
    post_id: str,
    visibility: PostVisibility = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == post_id, Post.is_active == True).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your post")
    post.visibility = visibility
    db.commit()
    db.refresh(post)
    return _build_post_out(post, db, current_user.id)


@router.delete("/{post_id}", status_code=204)
def delete_post(post_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    post.is_active = False
    db.commit()
