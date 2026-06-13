from __future__ import annotations

import logging
from collections import defaultdict, deque
from hashlib import sha256
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from pydantic import BaseModel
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
from content_svc.core.rewards import is_rewardable_post
from content_svc.core.services import (
    attach_post_to_matchup,
    enter_ranked_queue,
    fetch_followed_ids,
    fetch_follow_statuses,
    fetch_user_profiles,
    register_post_streak,
    register_battle_streak,
)
from content_svc.services.storage import save_video, save_image

logger = logging.getLogger("vibe.content")
router = APIRouter(prefix="/posts", tags=["posts"])

_FREESTYLE_SENTINELS = {"", "freestyle", "none", "null", "undefined"}


def _clean_vibe_id(vibe_id: Optional[str]) -> Optional[str]:
    value = (vibe_id or "").strip()
    if value.lower() in _FREESTYLE_SENTINELS:
        return None
    return value


def _build_post_outs(
    posts: List[Post],
    db: Session,
    current_user_id: str,
    profiles: Optional[Dict[str, Dict]] = None,
    follow_statuses: Optional[Dict[str, bool]] = None,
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
    follow_statuses = follow_statuses or {}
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
            vibe_prompt=post.vibe.prompt_text if post.vibe else None,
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
            is_following=None if post.user_id == current_user_id else follow_statuses.get(post.user_id, False),
            is_ranked=bool(post.is_ranked),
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


def _discovery_score(
    post: Post,
    like_counts: Dict[str, int],
    current_user_id: str,
    now: datetime,
    shuffle_seed: str | None,
) -> float:
    created_at = post.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    age_hours = max(0.0, (now - created_at).total_seconds() / 3600)
    recency_score = 1 / (1 + (age_hours / 72))
    rating_score = (post.avg_rating / 5) if post.rating_count else 0.5
    engagement_score = min((float(post.rating_count or 0) + like_counts.get(post.id, 0)) / 12, 1)
    seed = shuffle_seed or "stable"
    jitter_seed = sha256(f"{current_user_id}:{seed}:{post.id}".encode("utf-8")).hexdigest()[:8]
    jitter_score = int(jitter_seed, 16) / 0xFFFFFFFF

    if shuffle_seed:
        return (
            recency_score * 0.30
            + rating_score * 0.20
            + engagement_score * 0.10
            + jitter_score * 0.40
        )

    return (
        recency_score * 0.45
        + rating_score * 0.25
        + engagement_score * 0.20
        + jitter_score * 0.10
    )


def _rank_discovery_posts(
    posts: List[Post],
    db: Session,
    current_user_id: str,
    limit: int,
    shuffle_seed: str | None = None,
) -> List[Post]:
    """
    Keep discovery simple but less repetitive than pure newest-first:
    score recent/liked/rated posts, then round-robin authors so one uploader
    cannot fill the first screen by themselves.
    """
    if not posts:
        return []

    post_ids = [p.id for p in posts]
    like_counts: Dict[str, int] = dict(
        db.query(Like.post_id, func.count(Like.id))
        .filter(Like.post_id.in_(post_ids))
        .group_by(Like.post_id)
        .all()
    )

    now = datetime.now(timezone.utc)
    scored = sorted(
        posts,
        key=lambda p: _discovery_score(p, like_counts, current_user_id, now, shuffle_seed),
        reverse=True,
    )

    buckets = defaultdict(deque)
    author_order: list[str] = []
    for post in scored:
        if post.user_id not in buckets:
            author_order.append(post.user_id)
        buckets[post.user_id].append(post)

    ranked: list[Post] = []
    last_author: str | None = None
    while len(ranked) < limit and any(buckets.values()):
        chosen_author = None
        has_alternative = sum(1 for bucket in buckets.values() if bucket) > 1
        for author_id in author_order:
            if buckets[author_id] and (author_id != last_author or not has_alternative):
                chosen_author = author_id
                break
        if chosen_author is None:
            break
        ranked.append(buckets[chosen_author].popleft())
        last_author = chosen_author

    return ranked


@router.post("", response_model=PostOut, status_code=201)
async def create_post(
    vibe_id: Optional[str] = Form(None),
    league_id: Optional[str] = Form(None),
    caption: Optional[str] = Form(None),
    visibility: PostVisibility = Form(PostVisibility.public),
    is_ranked: bool = Form(False),
    video: UploadFile = File(...),
    thumbnail: Optional[UploadFile] = File(None),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Create a post in one of two modes:
    - **Ranked** (`is_ranked=true`): entry into the weekly-vibe global ladder.
      The post is created QUEUED (hidden from every feed) and becomes public
      automatically when an opponent is matched. One ranked entry per vibe.
      Its visibility can never be changed afterwards.
    - **Normal**: a regular share with caption + chosen visibility
      (public / followers / private). Earns XP from engagement, never RP.
    """
    effective_vibe_id = _clean_vibe_id(vibe_id)

    # Rate limit check: 30 seconds cooldown per user
    latest_post = (
        db.query(Post)
        .filter(Post.user_id == current_user_id)
        .order_by(Post.created_at.desc())
        .first()
    )
    if latest_post:
        latest_created = latest_post.created_at
        if latest_created.tzinfo is None:
            latest_created = latest_created.replace(tzinfo=timezone.utc)
        now_utc = datetime.now(timezone.utc)
        if (now_utc - latest_created).total_seconds() < 30.0:
            raise HTTPException(
                status_code=429,
                detail="Çok sık paylaşım yapıyorsunuz. Lütfen 30 saniye bekleyin.",
            )

    vibe = db.query(Vibe).filter(Vibe.id == effective_vibe_id).first() if effective_vibe_id else None
    if effective_vibe_id and not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")

    now = datetime.now(timezone.utc)
    if vibe:
        vibe_end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
        if now > vibe_end:
            raise HTTPException(status_code=400, detail="Submission window for this vibe has closed")

    is_custom_battle_entry = (league_id or "").strip() == "CUSTOM_BATTLES"

    if is_ranked:
        if not vibe:
            raise HTTPException(status_code=400, detail="Ranked girişler için haftalık vibe gerekir")
        if (vibe.kind or "weekly") != "weekly":
            raise HTTPException(status_code=400, detail="Ranked girişler sadece haftanın vibe'ı ile yapılabilir")
        existing = db.query(Post).filter(
            Post.user_id == current_user_id,
            Post.vibe_id == effective_vibe_id,
            Post.is_ranked.is_(True),
            Post.is_active.is_(True),
        ).first()
        if existing:
            raise HTTPException(status_code=409, detail="Bu vibe için zaten ranked girişin var")
        # Hidden until an opponent is found.
        visibility = PostVisibility.queued
    elif visibility == PostVisibility.queued and not is_custom_battle_entry:
        raise HTTPException(status_code=400, detail="queued görünürlüğü sadece battle postları içindir")

    video_url = await save_video(video)
    thumbnail_url = await save_image(thumbnail) if thumbnail else None

    post = Post(
        user_id=current_user_id,
        league_id=league_id,
        vibe_id=effective_vibe_id,
        video_url=video_url,
        thumbnail_url=thumbnail_url,
        caption=caption,
        visibility=visibility,
        is_ranked=is_ranked,
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    # Register the daily outfit post: advances the post streak, awards
    # streak-scaled XP, bumps the lifetime post counter, evaluates badges, and
    # emits streak notifications. Fire-and-forget — never blocks creation.
    engagement = register_post_streak(current_user_id) if is_rewardable_post(db, post) else {}

    ranked_result = None
    if is_ranked:
        register_battle_streak(current_user_id)
        # Enter the global ranked queue; if an opponent is already waiting the
        # match is created immediately and both posts go public server-side.
        ranked_result = enter_ranked_queue(current_user_id, effective_vibe_id, post.id)

    # Also attach to a specific league matchup if league_id was provided
    raw_vibe_id = (vibe_id or "").strip()
    attach_vibe_id = raw_vibe_id if is_custom_battle_entry and raw_vibe_id else effective_vibe_id
    if league_id and attach_vibe_id:
        attach_post_to_matchup(
            league_id=league_id,
            vibe_id=attach_vibe_id,
            user_id=current_user_id,
            post_id=post.id,
        )

    db.refresh(post)  # ranked match may have published the post already
    profiles = fetch_user_profiles([current_user_id])
    out = _build_post_out(post, db, current_user_id, profiles)
    # Surface streak/XP/badge rewards so the client can celebrate instantly.
    out.engagement = engagement or None
    out.ranked = ranked_result or None
    return out


class PublishPostsRequest(BaseModel):
    post_ids: List[str]


class DeactivatePostRequest(BaseModel):
    post_id: str


@router.post("/internal/publish")
def publish_ranked_posts(body: PublishPostsRequest, db: Session = Depends(get_db)):
    """Internal: flip queued ranked posts public once a match is found.

    Called by league-service when a ranked matchup is created. Not reachable
    through the gateway (internal routes are blocked there).
    """
    published = []
    for post_id in body.post_ids:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post and post.visibility == PostVisibility.queued:
            post.visibility = PostVisibility.public
            published.append(post_id)
    db.commit()
    return {"published": published}


@router.post("/internal/deactivate")
def deactivate_ranked_post(body: DeactivatePostRequest, db: Session = Depends(get_db)):
    """Internal: withdraw a queued ranked post after a VS decline.

    The owner can submit a replacement; the withdrawn video stays out of every
    feed because it is no longer active.
    """
    post = db.query(Post).filter(Post.id == body.post_id).first()
    if not post:
        return {"deactivated": False, "reason": "not_found"}
    if not post.is_ranked:
        return {"deactivated": False, "reason": "not_ranked"}
    post.is_active = False
    post.visibility = PostVisibility.private
    db.commit()
    return {"deactivated": True, "post_id": body.post_id}


@router.get("/feed", response_model=PostFeedPage)
def get_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    vibe_id: Optional[str] = Query(None),
    league_id: Optional[str] = Query(None),
    following: bool = Query(False),
    include_own: bool = Query(False),
    shuffle_seed: Optional[str] = Query(None),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    # Eager-load the vibe relationship to avoid a lazy SELECT per post
    q = db.query(Post).options(joinedload(Post.vibe)).filter(Post.is_active.is_(True))

    if following:
        # Fetch the IDs of users the current user follows. Followers-only posts
        # are visible here; queued/private never leak.
        followed_ids = fetch_followed_ids(current_user_id)
        if not followed_ids:
            return PostFeedPage(posts=[], total=0, page=page, has_more=False)
        q = q.filter(
            Post.user_id.in_(followed_ids),
            Post.visibility.in_([PostVisibility.public, PostVisibility.followers]),
        )
    elif league_id:
        q = q.filter(
            Post.league_id == league_id,
            Post.visibility.notin_([PostVisibility.queued, PostVisibility.private]),
        )
    else:
        q = q.filter(Post.visibility == PostVisibility.public)

    if vibe_id:
        q = q.filter(Post.vibe_id == vibe_id)

    # Exclude already-rated posts from discovery feed. Own posts can be included
    # for the app's main feed preview, but they are not rateable.
    if not following:
        if not include_own:
            q = q.filter(Post.user_id != current_user_id)
        # Do not exclude already-rated posts from discovery feed so feed doesn't empty out after rating
        pass

    total = q.count()
    is_public_discovery = not following and not league_id
    if is_public_discovery:
        candidate_window = min(max(limit * 5, limit), 100)
        candidates = (
            q.order_by(Post.created_at.desc())
            .offset((page - 1) * candidate_window)
            .limit(candidate_window)
            .all()
        )
        posts = _rank_discovery_posts(candidates, db, current_user_id, limit, shuffle_seed)
        has_more = (page * candidate_window) < total
    else:
        posts = q.order_by(Post.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
        has_more = (page * limit) < total

    # Batch-hydrate usernames
    author_ids = list({p.user_id for p in posts})
    profiles = fetch_user_profiles(author_ids)
    follow_statuses = (
        {author_id: True for author_id in author_ids if following and author_id != current_user_id}
        if following
        else fetch_follow_statuses(current_user_id, author_ids)
    )

    return PostFeedPage(
        posts=_build_post_outs(posts, db, current_user_id, profiles, follow_statuses),
        total=total,
        page=page,
        has_more=has_more,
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
    # Privacy: queued/private posts are only visible to their owner.
    if post.user_id != current_user_id and post.visibility in (PostVisibility.queued, PostVisibility.private):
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
    # Ranked ladder posts are immutable: always public once matched, never
    # hideable — the battle's audience must be able to see both sides.
    if post.is_ranked:
        raise HTTPException(status_code=400, detail="Ranked postların görünürlüğü değiştirilemez")
    if visibility == PostVisibility.queued:
        raise HTTPException(status_code=400, detail="queued görünürlüğü manuel seçilemez")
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
