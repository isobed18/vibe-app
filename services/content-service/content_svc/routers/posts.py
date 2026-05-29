from __future__ import annotations

import logging
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, timezone

from content_svc.database import get_db
from content_svc.models.post import Post, PostVisibility
from content_svc.models.vibe import Vibe
from content_svc.models.rating import Rating
from content_svc.models.like import Like
from content_svc.models.comment import Comment
from content_svc.schemas.post import PostOut, PostFeedPage
from content_svc.core.auth import get_current_user_id
from content_svc.core.services import (
    attach_post_to_matchup,
    enter_ranked_queue,
    fetch_followed_ids,
    fetch_user_profiles,
    register_post_streak,
)
from content_svc.services.storage import save_video, save_image

logger = logging.getLogger("vibe.content")
router = APIRouter(prefix="/posts", tags=["posts"])


def _build_post_outs(
    posts: List[Post],
    db: Session,
    current_user_id: str,
    profiles: Optional[Dict[str, Dict]] = None,
) -> List[PostOut]:
    """
    Build PostOut objects for a list of posts using BATCH queries.

    Instead of N+1 queries (one per post for likes/comments/ratings), this issues
    a fixed number of aggregate queries regardless of page size:
      • like counts grouped by post_id
      • comment counts grouped by post_id
      • the current user's likes among these posts
      • the current user's ratings among these posts
    """
    if not posts:
        return []

    profiles = profiles or {}
    post_ids = [p.id for p in posts]

    # 1) Like counts per post (single grouped query)
    like_counts: Dict[str, int] = dict(
        db.query(Like.post_id, func.count(Like.id))
        .filter(Like.post_id.in_(post_ids))
        .group_by(Like.post_id)
        .all()
    )

    # 2) Comment counts per post (single grouped query)
    comment_counts: Dict[str, int] = dict(
        db.query(Comment.post_id, func.count(Comment.id))
        .filter(Comment.post_id.in_(post_ids), Comment.is_active == "1")
        .group_by(Comment.post_id)
        .all()
    )

    # 3) Which of these posts the current user already liked (single query)
    liked_ids = {
        pid for (pid,) in db.query(Like.post_id)
        .filter(Like.post_id.in_(post_ids), Like.user_id == current_user_id)
        .all()
    }

    # 4) The current user's ratings for these posts (single query)
    user_ratings: Dict[str, int] = dict(
        db.query(Rating.post_id, Rating.score)
        .filter(Rating.post_id.in_(post_ids), Rating.rater_id == current_user_id)
        .all()
    )

    out: List[PostOut] = []
    for post in posts:
        profile = profiles.get(post.user_id, {})
        out.append(PostOut(
            id=post.id,
            user_id=post.user_id,
            username=profile.get("username") or post.user_id,
            avatar_url=profile.get("avatar_url"),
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
            user_rating=user_ratings.get(post.id),
            like_count=like_counts.get(post.id, 0),
            user_liked=post.id in liked_ids,
            comment_count=comment_counts.get(post.id, 0),
        ))
    return out


def _build_post_out(
    post: Post,
    db: Session,
    current_user_id: str,
    profiles: Optional[Dict[str, Dict]] = None,
) -> PostOut:
    """Single-post convenience wrapper around the batch builder."""
    return _build_post_outs([post], db, current_user_id, profiles)[0]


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
    db.commit()
    db.refresh(post)

    # Register the daily outfit post: advances the post streak, awards
    # streak-scaled XP, bumps the lifetime post counter, evaluates badges, and
    # emits streak notifications. Fire-and-forget — never blocks creation.
    register_post_streak(current_user_id)

    # Always auto-enter ranked queue for this vibe (league-service deduplicates)
    if visibility == PostVisibility.public:
        enter_ranked_queue(current_user_id, vibe_id, post.id)

    # Also attach to a specific league matchup if league_id was provided
    if league_id:
        attach_post_to_matchup(
            league_id=league_id,
            vibe_id=vibe_id,
            user_id=current_user_id,
            post_id=post.id,
        )

    profiles = fetch_user_profiles([current_user_id])
    return _build_post_out(post, db, current_user_id, profiles)


@router.get("/feed", response_model=PostFeedPage)
def get_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    vibe_id: Optional[str] = Query(None),
    league_id: Optional[str] = Query(None),
    following: bool = Query(False),
    include_own: bool = Query(False),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    # Eager-load the vibe relationship to avoid a lazy SELECT per post
    q = db.query(Post).options(joinedload(Post.vibe)).filter(Post.is_active.is_(True))

    if following:
        # Fetch the IDs of users the current user follows
        followed_ids = fetch_followed_ids(current_user_id)
        if not followed_ids:
            return PostFeedPage(posts=[], total=0, page=page, has_more=False)
        q = q.filter(Post.user_id.in_(followed_ids))
    elif league_id:
        q = q.filter(Post.league_id == league_id)
    else:
        q = q.filter(Post.visibility == PostVisibility.public)

    if vibe_id:
        q = q.filter(Post.vibe_id == vibe_id)

    # Exclude already-rated posts from discovery feed. Own posts can be included
    # for the app's main feed preview, but they are not rateable.
    if not following:
        if not include_own:
            q = q.filter(Post.user_id != current_user_id)
        # Correlated subquery — selects only the post_id column and lets the DB
        # do the exclusion, instead of pulling every rating row into Python.
        rated_subq = (
            db.query(Rating.post_id)
            .filter(Rating.rater_id == current_user_id)
            .subquery()
        )
        q = q.filter(Post.id.notin_(db.query(rated_subq.c.post_id)))

    total = q.count()
    posts = q.order_by(Post.created_at.desc()).offset((page - 1) * limit).limit(limit).all()

    # Batch-hydrate usernames
    author_ids = list({p.user_id for p in posts})
    profiles = fetch_user_profiles(author_ids)

    return PostFeedPage(
        posts=_build_post_outs(posts, db, current_user_id, profiles),
        total=total,
        page=page,
        has_more=(page * limit) < total,
    )


@router.get("/mine", response_model=List[PostOut])
def my_posts(
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    posts = (
        db.query(Post)
        .options(joinedload(Post.vibe))
        .filter(Post.user_id == current_user_id, Post.is_active.is_(True))
        .order_by(Post.created_at.desc())
        .all()
    )
    profiles = fetch_user_profiles([current_user_id])
    return _build_post_outs(posts, db, current_user_id, profiles)


@router.get("/{post_id}", response_model=PostOut)
def get_post(
    post_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    profiles = fetch_user_profiles([post.user_id])
    return _build_post_out(post, db, current_user_id, profiles)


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
    profiles = fetch_user_profiles([post.user_id])
    return _build_post_out(post, db, current_user_id, profiles)


@router.delete("/{post_id}", status_code=204)
def delete_post(
    post_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not authorized")
    post.is_active = False
    db.commit()
