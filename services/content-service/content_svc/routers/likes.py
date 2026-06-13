"""Likes endpoints — toggle like / get like status for a post."""
from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from content_svc.database import get_db
from content_svc.models.post import Post
from content_svc.models.like import Like
from content_svc.schemas.social import LikeStatusOut
from content_svc.core.auth import get_current_user_id
from content_svc.core.rewards import is_rewardable_post
from content_svc.core.services import notify_post_interaction, award_xp
from content_svc.core.economy import LIKE_RECEIVED_XP

logger = logging.getLogger("vibe.content")
router = APIRouter(prefix="/posts", tags=["likes"])


@router.post("/{post_id}/like", response_model=LikeStatusOut)
def toggle_like(
    post_id: str,
    background_tasks: BackgroundTasks,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Toggle like on a post. Returns new like status and count."""
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    existing = (
        db.query(Like)
        .filter(Like.user_id == current_user_id, Like.post_id == post_id)
        .first()
    )

    if existing:
        db.delete(existing)
        db.commit()
        liked = False
    else:
        like = Like(user_id=current_user_id, post_id=post_id)
        db.add(like)
        db.commit()
        liked = True
        # Notify + reward the post owner — only on a *new* like, never on
        # unlike/self. XP only (no RP): likes feed level progression, not rank.
        if post.user_id and post.user_id != current_user_id:
            background_tasks.add_task(
                notify_post_interaction, current_user_id, post.user_id, post_id, "like"
            )
            if is_rewardable_post(db, post):
                background_tasks.add_task(
                    award_xp, post.user_id, LIKE_RECEIVED_XP, "like_received"
                )

    like_count = db.query(Like).filter(Like.post_id == post_id).count()
    return LikeStatusOut(liked=liked, like_count=like_count)


@router.get("/{post_id}/like", response_model=LikeStatusOut)
def get_like_status(
    post_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Get current user's like status and total like count for a post."""
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    liked = (
        db.query(Like)
        .filter(Like.user_id == current_user_id, Like.post_id == post_id)
        .first()
    ) is not None

    like_count = db.query(Like).filter(Like.post_id == post_id).count()
    return LikeStatusOut(liked=liked, like_count=like_count)
