"""
Internal service-to-service endpoints.
These are NOT exposed through the nginx gateway — only reachable within the
Docker network (league-service → user-service:8001/internal/...).

Endpoints:
  GET  /internal/users?ids=id1,id2,...     — batch username/profile lookup
  POST /internal/users/{user_id}/award     — award XP + RP after matchup resolve
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from user_svc.database import get_db
from user_svc.core.xp import award_xp
from user_svc.core.rank import award_rank_points
from user_svc.models.user import User

router = APIRouter(prefix="/internal", tags=["internal"])


class AwardRequest(BaseModel):
    xp: int = 0
    rp: int = 0
    reason: str = "internal"


@router.get("/users")
def internal_batch_users(
    ids: str = Query(..., description="Comma-separated user IDs"),
    db: Session = Depends(get_db),
):
    """
    Batch username lookup for cross-service use.
    GET /internal/users?ids=id1,id2,id3
    Returns: {user_id: {id, username, avatar_url, rank_tier}}
    """
    user_ids = [uid.strip() for uid in ids.split(",") if uid.strip()]
    if not user_ids:
        return {}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    return {
        u.id: {
            "id": u.id,
            "username": u.username,
            "avatar_url": u.avatar_url,
            "rank_tier": u.rank_tier.value if hasattr(u.rank_tier, "value") else u.rank_tier,
        }
        for u in users
    }


@router.post("/users/{user_id}/award")
def internal_award(
    user_id: str,
    body: AwardRequest,
    db: Session = Depends(get_db),
):
    """
    Award XP and/or RP to a user (called by league-service after matchup resolve).
    POST /internal/users/{user_id}/award
    Body: {xp: int, rp: int, reason: str}
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    leveled_up = False
    if body.xp != 0:
        result = award_xp(db, user_id, body.xp, body.reason)
        if result:
            user, leveled_up = result

    if body.rp != 0:
        award_rank_points(db, user_id, body.rp)

    db.commit()
    db.refresh(user)
    tier = user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier
    return {
        "user_id": user_id,
        "new_xp": user.xp,
        "new_level": user.level,
        "leveled_up": leveled_up,
        "new_rank_points": user.rank_points,
        "new_rank_tier": tier,
        "reason": body.reason,
    }
