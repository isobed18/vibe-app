"""Comments endpoints — list, add, and delete comments on posts."""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from content_svc.database import get_db
from content_svc.models.post import Post
from content_svc.models.comment import Comment
from content_svc.schemas.social import CommentOut, CommentCreate, CommentListOut
from content_svc.core.auth import get_current_user_id
from content_svc.core.rewards import is_rewardable_post
from content_svc.core.services import fetch_user_profiles, notify_post_interaction, award_xp
from content_svc.core.economy import COMMENT_RECEIVED_XP

logger = logging.getLogger("vibe.content")
router = APIRouter(prefix="/posts", tags=["comments"])


def _build_comment_out(comment: Comment, profiles: Optional[dict] = None) -> CommentOut:
    profile = (profiles or {}).get(comment.user_id, {})
    return CommentOut(
        id=comment.id,
        post_id=comment.post_id,
        user_id=comment.user_id,
        username=profile.get("username") or comment.user_id,
        avatar_url=profile.get("avatar_url"),
        text=comment.text,
        created_at=comment.created_at,
    )


@router.get("/{post_id}/comments", response_model=CommentListOut)
def list_comments(
    post_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List all active comments for a post."""
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    comments = (
        db.query(Comment)
        .filter(Comment.post_id == post_id, Comment.is_active == "1")
        .order_by(Comment.created_at.asc())
        .all()
    )

    author_ids = list({c.user_id for c in comments})
    profiles = fetch_user_profiles(author_ids) if author_ids else {}

    return CommentListOut(
        comments=[_build_comment_out(c, profiles) for c in comments],
        total=len(comments),
    )


@router.post("/{post_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    post_id: str,
    body: CommentCreate,
    background_tasks: BackgroundTasks,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Add a comment to a post."""
    post = db.query(Post).filter(Post.id == post_id, Post.is_active.is_(True)).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Comment text cannot be empty")
    if len(text) > 500:
        raise HTTPException(status_code=400, detail="Comment too long (max 500 chars)")

    comment = Comment(user_id=current_user_id, post_id=post_id, text=text)
    db.add(comment)
    db.commit()
    db.refresh(comment)

    # Notify + reward the post owner (XP only, not RP), skipping self-comments.
    if post.user_id and post.user_id != current_user_id:
        excerpt = text if len(text) <= 80 else text[:77] + "…"
        background_tasks.add_task(
            notify_post_interaction, current_user_id, post.user_id, post_id, "comment", excerpt
        )
        if is_rewardable_post(db, post):
            background_tasks.add_task(
                award_xp, post.user_id, COMMENT_RECEIVED_XP, "comment_received"
            )

    profiles = fetch_user_profiles([current_user_id])
    return _build_comment_out(comment, profiles)


@router.delete("/{post_id}/comments/{comment_id}", status_code=204)
def delete_comment(
    post_id: str,
    comment_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Soft-delete a comment. Only the comment author can delete."""
    comment = (
        db.query(Comment)
        .filter(
            Comment.id == comment_id,
            Comment.post_id == post_id,
            Comment.is_active == "1",
        )
        .first()
    )
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not your comment")

    comment.is_active = "0"
    db.commit()
