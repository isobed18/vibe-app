from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from user_svc.database import get_db
from user_svc.core.auth import get_current_user
from user_svc.core.xp import award_xp, XP_GAINS
from user_svc.core.notifications import notify_new_follower
from user_svc.core.achievements import evaluate_achievements
from user_svc.models.user import User
from user_svc.models.follow import UserFollow
from user_svc.schemas.follow import PublicProfileOut

router = APIRouter(prefix="", tags=["follows"])


# ─── Follow / Unfollow ───────────────────────────────────────────────────────

@router.post("/follows/{user_id}", status_code=status.HTTP_201_CREATED)
def follow_user(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user_id == current_user.id:
        raise HTTPException(400, "Kendinizi takip edemezsiniz")

    target = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not target:
        raise HTTPException(404, "Kullanıcı bulunamadı")

    existing = db.query(UserFollow).filter(
        UserFollow.follower_id == current_user.id,
        UserFollow.following_id == user_id,
    ).first()
    if existing:
        raise HTTPException(409, "Zaten takip ediyorsunuz")

    follow = UserFollow(follower_id=current_user.id, following_id=user_id)
    db.add(follow)

    # Update denormalized counts
    current_user.following_count += 1
    target.followers_count += 1

    # XP for being followed
    award_xp(db, user_id, XP_GAINS["new_follower"], "new_follower", current_user.id)

    # Notification
    notify_new_follower(db, follower=current_user, following=target)

    # The followed user may have crossed a follower-count badge threshold.
    evaluate_achievements(db, target)

    db.commit()
    return {"followed": True, "following_id": user_id}


@router.delete("/follows/{user_id}", status_code=status.HTTP_200_OK)
def unfollow_user(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    follow = db.query(UserFollow).filter(
        UserFollow.follower_id == current_user.id,
        UserFollow.following_id == user_id,
    ).first()
    if not follow:
        raise HTTPException(404, "Takip ilişkisi bulunamadı")

    db.delete(follow)

    target = db.query(User).filter(User.id == user_id).first()
    current_user.following_count = max(0, current_user.following_count - 1)
    if target:
        target.followers_count = max(0, target.followers_count - 1)

    db.commit()
    return {"unfollowed": True, "following_id": user_id}


# ─── Followers / Following lists ─────────────────────────────────────────────

@router.get("/users/{user_id}/followers", response_model=List[PublicProfileOut])
def get_followers(
    user_id: str,
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(404, "Kullanıcı bulunamadı")

    follows = (
        db.query(UserFollow)
        .filter(UserFollow.following_id == user_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    follower_ids = [f.follower_id for f in follows]
    users = db.query(User).filter(User.id.in_(follower_ids)).all()

    # Determine which ones current user follows
    my_follows = set(
        r[0] for r in db.query(UserFollow.following_id).filter(
            UserFollow.follower_id == current_user.id,
            UserFollow.following_id.in_(follower_ids)
        ).all()
    )

    return [_to_public_profile(u, current_user.id, my_follows) for u in users]


@router.get("/users/{user_id}/following", response_model=List[PublicProfileOut])
def get_following(
    user_id: str,
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(404, "Kullanıcı bulunamadı")

    follows = (
        db.query(UserFollow)
        .filter(UserFollow.follower_id == user_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    following_ids = [f.following_id for f in follows]
    users = db.query(User).filter(User.id.in_(following_ids)).all()

    my_follows = set(
        r[0] for r in db.query(UserFollow.following_id).filter(
            UserFollow.follower_id == current_user.id,
            UserFollow.following_id.in_(following_ids)
        ).all()
    )

    return [_to_public_profile(u, current_user.id, my_follows) for u in users]


# ─── Public profile ───────────────────────────────────────────────────────────

@router.get("/users/{user_id}/profile", response_model=PublicProfileOut)
def get_public_profile(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(404, "Kullanıcı bulunamadı")

    my_follows = set()
    if user_id != current_user.id:
        existing = db.query(UserFollow).filter(
            UserFollow.follower_id == current_user.id,
            UserFollow.following_id == user_id,
        ).first()
        if existing:
            my_follows.add(user_id)

    return _to_public_profile(user, current_user.id, my_follows)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _to_public_profile(user: User, current_user_id: str, my_follow_ids: set) -> dict:
    tier = user.rank_tier.value if hasattr(user.rank_tier, 'value') else user.rank_tier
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
        "is_following": user.id in my_follow_ids if user.id != current_user_id else None,
        "created_at": user.created_at,
    }
