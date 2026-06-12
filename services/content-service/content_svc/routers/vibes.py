from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import List
from datetime import datetime, timezone
import logging

import httpx

from content_svc.config import USER_SERVICE_URL
from content_svc.database import get_db
from content_svc.models.vibe import Vibe
from content_svc.schemas.vibe import VibeCreate, VibeOut
from content_svc.core.auth import get_current_user_id

logger = logging.getLogger("vibe.content")
router = APIRouter(prefix="/vibes", tags=["vibes"])

# The official weekly vibe IS the global ranked ladder — only the server/admin
# may create or delete one. Custom (friend-challenge) vibes are unprivileged
# but are invisible to /vibes/current and /vibes listings.
_WEEKLY_FILTER = or_(Vibe.kind == "weekly", Vibe.kind.is_(None))


def _is_admin(user_id: str) -> bool:
    try:
        r = httpx.get(f"{USER_SERVICE_URL}/internal/users", params={"ids": user_id}, timeout=3.0)
        if r.status_code == 200:
            return bool((r.json().get(user_id) or {}).get("is_admin"))
    except Exception as exc:
        logger.warning("admin lookup failed for %s: %s", user_id, exc)
    return False


def _enrich(vibe: Vibe) -> VibeOut:
    now = datetime.now(timezone.utc)
    start = vibe.start_at.replace(tzinfo=timezone.utc) if vibe.start_at.tzinfo is None else vibe.start_at
    end = vibe.end_at.replace(tzinfo=timezone.utc) if vibe.end_at.tzinfo is None else vibe.end_at
    is_active = start <= now <= end
    hours_remaining = max(0, (end - now).total_seconds() / 3600) if is_active else None
    out = VibeOut.model_validate(vibe)
    out.is_active = is_active
    out.hours_remaining = round(hours_remaining, 1) if hours_remaining is not None else None
    return out


@router.get("/current", response_model=VibeOut)
def get_current_vibe(db: Session = Depends(get_db), current_user_id: str = Depends(get_current_user_id)):
    """The official weekly (ranked) vibe — custom challenge vibes never qualify."""
    now = datetime.now(timezone.utc)
    vibe = (
        db.query(Vibe)
        .filter(_WEEKLY_FILTER, Vibe.start_at <= now, Vibe.end_at >= now)
        .order_by(Vibe.start_at.desc())
        .first()
    )
    if not vibe:
        raise HTTPException(status_code=404, detail="No active vibe this week")
    return _enrich(vibe)


@router.get("", response_model=List[VibeOut])
def list_vibes(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    vibes = (
        db.query(Vibe)
        .filter(_WEEKLY_FILTER)
        .order_by(Vibe.start_at.desc())
        .offset(skip).limit(limit).all()
    )
    return [_enrich(v) for v in vibes]


@router.get("/{vibe_id}", response_model=VibeOut)
def get_vibe(vibe_id: str, db: Session = Depends(get_db), current_user_id: str = Depends(get_current_user_id)):
    vibe = db.query(Vibe).filter(Vibe.id == vibe_id).first()
    if not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")
    return _enrich(vibe)


@router.post("", response_model=VibeOut, status_code=201)
def create_vibe(body: VibeCreate, db: Session = Depends(get_db), current_user_id: str = Depends(get_current_user_id)):
    if body.end_at <= body.start_at:
        raise HTTPException(status_code=400, detail="end_at must be after start_at")

    payload = body.model_dump()
    requested_kind = payload.get("kind") or "weekly"
    if requested_kind == "weekly" and not _is_admin(current_user_id):
        # Non-admins can only create CUSTOM vibes (friend challenges). The
        # weekly ranked vibe is server-owned — silently downgrade instead of
        # letting a challenge hijack the global ladder.
        payload["kind"] = "custom"

    vibe = Vibe(**payload)
    db.add(vibe)
    db.commit()
    db.refresh(vibe)
    return _enrich(vibe)


@router.delete("/{vibe_id}", status_code=204)
def delete_vibe(vibe_id: str, db: Session = Depends(get_db), current_user_id: str = Depends(get_current_user_id)):
    vibe = db.query(Vibe).filter(Vibe.id == vibe_id).first()
    if not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")
    if (vibe.kind or "weekly") == "weekly" and not _is_admin(current_user_id):
        raise HTTPException(status_code=403, detail="Only admins can delete the weekly vibe")
    db.delete(vibe)
    db.commit()
