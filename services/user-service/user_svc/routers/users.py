from fastapi import APIRouter, Depends, HTTPException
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
    return current_user


@router.put("/me", response_model=UserOut)
def update_me(
    body: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update the current user's bio and/or avatar_url."""
    if body.bio is not None:
        current_user.bio = body.bio
    if body.avatar_url is not None:
        current_user.avatar_url = body.avatar_url
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/me/xp", response_model=dict)
def get_me_xp(current_user: User = Depends(get_current_user)):
    """Return XP progress info for the current user."""
    return xp_to_next_level(current_user.xp)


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
        "is_following": is_following,
        "created_at": user.created_at,
    }
