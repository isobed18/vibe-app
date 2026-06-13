from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from user_svc.database import get_db
from user_svc.core.auth import get_current_user
from user_svc.core.xp import xp_to_next_level
from user_svc.models.user import User
from user_svc.models.follow import UserFollow
from user_svc.schemas.user import UserOut, UserUpdate
from user_svc.schemas.follow import PublicProfileOut

router = APIRouter(prefix="/users", tags=["users"])


# ── Auth user endpoints ───────────────────────────────────────────────────────

@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the current user's full profile including XP level progress."""
    from user_svc.core.post_streak import effective_streak
    current_user.post_streak = effective_streak(current_user)
    return current_user


@router.put("/me", response_model=UserOut)
def update_me(
    body: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update the current user's bio, avatar_url and/or gender."""
    if body.bio is not None:
        current_user.bio = body.bio
    if body.avatar_url is not None:
        current_user.avatar_url = body.avatar_url
    if body.gender is not None:
        current_user.gender = body.gender
    db.commit()
    db.refresh(current_user)
    from user_svc.core.post_streak import effective_streak
    current_user.post_streak = effective_streak(current_user)
    return current_user


@router.get("/me/xp", response_model=dict)
def get_me_xp(current_user: User = Depends(get_current_user)):
    """Return XP progress info for the current user."""
    return xp_to_next_level(current_user.xp)


@router.get("/me/streak", response_model=dict)
def get_me_streak(current_user: User = Depends(get_current_user)):
    """Return the current user's 7-day outfit-post streak view."""
    from user_svc.core.post_streak import week_view
    return week_view(current_user)


# ── Leaderboard ───────────────────────────────────────────────────────────────
# NOTE: must be declared BEFORE the catch-all `/{user_id}` route below, otherwise
# "leaderboard" would be captured as a user_id path param.

@router.get("/leaderboard", response_model=dict)
def leaderboard(
    metric: Literal["rank_points", "xp"] = Query("rank_points"),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Global leaderboard ranked by `rank_points` (default) or `xp`.

    Returns the top `limit` players plus the caller's own rank (even if they
    fall outside the top list) — so every user always sees where they stand.
    """
    sort_col = User.rank_points if metric == "rank_points" else User.xp

    top = (
        db.query(User)
        .filter(User.is_active.is_(True))
        .order_by(sort_col.desc(), User.created_at.asc())
        .limit(limit)
        .all()
    )

    def _entry(rank: int, u: User) -> dict:
        tier = u.rank_tier.value if hasattr(u.rank_tier, "value") else u.rank_tier
        return {
            "rank": rank,
            "id": u.id,
            "username": u.username,
            "avatar_url": u.avatar_url,
            "level": u.level,
            "rank_tier": tier,
            "rank_points": u.rank_points,
            "xp": u.xp,
            "current_streak": u.current_streak,
            "is_me": u.id == current_user.id,
            "score": getattr(u, metric),
        }

    entries = [_entry(i + 1, u) for i, u in enumerate(top)]

    # Caller's own standing — computed as (number of users strictly ahead) + 1.
    my_score = getattr(current_user, metric)
    ahead = (
        db.query(User)
        .filter(User.is_active.is_(True), sort_col > my_score)
        .count()
    )
    my_rank = ahead + 1

    return {
        "metric": metric,
        "entries": entries,
        "me": _entry(my_rank, current_user),
    }


@router.get("/search", response_model=list[PublicProfileOut])
def search_users(
    q: str = Query(..., min_length=1, max_length=40),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Search active users by username for the follow flow."""
    needle = f"%{q.strip()}%"
    users = (
        db.query(User)
        .filter(
            User.is_active.is_(True),
            User.username.ilike(needle),
        )
        .order_by(User.followers_count.desc(), User.created_at.asc())
        .limit(limit)
        .all()
    )
    ids = [u.id for u in users if u.id != current_user.id]
    followed = set(
        row[0]
        for row in db.query(UserFollow.following_id)
        .filter(
            UserFollow.follower_id == current_user.id,
            UserFollow.following_id.in_(ids),
        )
        .all()
    ) if ids else set()

    def _public(user: User) -> dict:
        tier = user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier
        from user_svc.core.post_streak import effective_streak
        return {
            "id": user.id,
            "username": user.username,
            "avatar_url": user.avatar_url,
            "bio": user.bio,
            "total_points": user.total_points,
            "xp": user.xp,
            "level": user.level,
            "rank_tier": tier,
            "rank_points": user.rank_points,
            "followers_count": user.followers_count,
            "following_count": user.following_count,
            "post_streak": effective_streak(user),
            "longest_post_streak": user.longest_post_streak or 0,
            "battle_streak": user.battle_streak or 0,
            "longest_battle_streak": user.longest_battle_streak or 0,
            "is_following": user.id in followed if user.id != current_user.id else None,
            "created_at": user.created_at,
        }

    return [_public(user) for user in users]


@router.get("/{user_id}", response_model=PublicProfileOut)
def get_user(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return a user's public profile. is_following is computed relative to the caller."""
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    is_following = None
    if user_id != current_user.id:
        existing = db.query(UserFollow).filter(
            UserFollow.follower_id == current_user.id,
            UserFollow.following_id == user_id,
        ).first()
        is_following = existing is not None

    tier = user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier

    from user_svc.core.post_streak import effective_streak
    return {
        "id": user.id,
        "username": user.username,
        "avatar_url": user.avatar_url,
        "bio": user.bio,
        "total_points": user.total_points,
        "xp": user.xp,
        "level": user.level,
        "rank_tier": tier,
        "rank_points": user.rank_points,
        "followers_count": user.followers_count,
        "following_count": user.following_count,
        "post_streak": effective_streak(user),
        "longest_post_streak": user.longest_post_streak or 0,
        "battle_streak": user.battle_streak or 0,
        "longest_battle_streak": user.longest_battle_streak or 0,
        "is_following": is_following,
        "created_at": user.created_at,
    }
