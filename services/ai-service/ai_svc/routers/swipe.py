"""Swipe feed & actions."""
from __future__ import annotations
import json
import logging
import os
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ai_svc.database import get_db
from ai_svc.config import USER_SERVICE_URL
from ai_svc.core.auth import get_current_user_id
from ai_svc.models.swipe import SwipeItem, SwipeAction
from ai_svc.schemas.swipe import SwipeRequest, SwipeItemOut, SwipeFeedOut, SwipeActionOut, SwipeStatsOut

logger = logging.getLogger("vibe.ai")
router = APIRouter(prefix="/swipe", tags=["swipe"])

# Daily swipe budget: enough signal for the taste profile without doomswiping.
DAILY_SWIPE_LIMIT = int(os.getenv("DAILY_SWIPE_LIMIT", "40"))


def _swipes_today(db: Session, user_id: str) -> int:
    from datetime import datetime, timezone
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(SwipeAction)
        .filter(SwipeAction.user_id == user_id, SwipeAction.created_at >= day_start)
        .count()
    )


def _fetch_user_gender(user_id: str) -> Optional[str]:
    """Get the user's gender from user-service (None on any failure)."""
    try:
        r = httpx.get(f"{USER_SERVICE_URL}/internal/users", params={"ids": user_id}, timeout=3.0)
        if r.status_code == 200:
            return (r.json().get(user_id) or {}).get("gender")
    except Exception as exc:
        logger.warning("_fetch_user_gender failed for %s: %s", user_id, exc)
    return None


def _item_to_out(item: SwipeItem) -> SwipeItemOut:
    style_tags = None
    if item.style_tags:
        try:
            style_tags = json.loads(item.style_tags)
        except Exception:
            style_tags = []
    colors = None
    if item.colors:
        try:
            colors = json.loads(item.colors)
        except Exception:
            colors = []
    return SwipeItemOut(
        id=item.id, name=item.name, description=item.description, image_url=item.image_url,
        category=item.category, subcategory=item.subcategory, brand=item.brand,
        style_tags=style_tags, colors=colors, pattern=item.pattern,
        season=item.season, formality=item.formality, price=item.price,
        gender=item.gender,
    )


@router.get("/feed")
def swipe_feed(
    limit: int = Query(20, ge=1, le=50),
    category: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    swiped_ids = select(SwipeAction.item_id).where(SwipeAction.user_id == user_id)
    q = db.query(SwipeItem).filter(SwipeItem.id.notin_(swiped_ids))

    # Swipe is Polyvore-only when a Polyvore deck exists. Gender-filter it to the
    # user's gender (unisex / untagged items are always shown).
    has_polyvore = db.query(SwipeItem.id).filter(SwipeItem.source == "polyvore").first() is not None
    if has_polyvore:
        q = q.filter(SwipeItem.source == "polyvore")
        gender = _fetch_user_gender(user_id)
        if gender in ("male", "female"):
            q = q.filter(or_(SwipeItem.gender == gender,
                             SwipeItem.gender == "unisex",
                             SwipeItem.gender.is_(None)))
    elif db.query(SwipeItem.id).filter(SwipeItem.source == "style_dataset").first():
        q = q.filter(SwipeItem.source == "style_dataset")

    if category:
        q = q.filter(SwipeItem.category == category)
    total_remaining = q.count()
    # Deterministic order: the deck continues exactly where the user left off
    # (already-swiped items are excluded above), instead of reshuffling on
    # every focus/refetch.
    items = q.order_by(SwipeItem.id.asc()).limit(limit).all()
    daily_remaining = max(0, DAILY_SWIPE_LIMIT - _swipes_today(db, user_id))
    out = SwipeFeedOut(items=[_item_to_out(i) for i in items], remaining=total_remaining)
    payload = out.model_dump()
    payload["daily_remaining"] = daily_remaining
    payload["daily_limit"] = DAILY_SWIPE_LIMIT
    return payload


@router.post("", response_model=SwipeActionOut)
@router.post("/", response_model=SwipeActionOut)
def swipe(
    body: SwipeRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    if body.action not in ("like", "dislike", "superlike", "save"):
        raise HTTPException(400, "action must be like|dislike|superlike|save")
    if _swipes_today(db, user_id) >= DAILY_SWIPE_LIMIT:
        raise HTTPException(429, f"Günlük swipe limitine ulaştın ({DAILY_SWIPE_LIMIT}). Yarın devam!")
    item = db.query(SwipeItem).filter(SwipeItem.id == body.item_id).first()
    if not item:
        raise HTTPException(404, "Item not found")
    existing = db.query(SwipeAction).filter(
        SwipeAction.user_id == user_id, SwipeAction.item_id == body.item_id
    ).first()
    if existing:
        raise HTTPException(409, "Already swiped this item")
    action = SwipeAction(user_id=user_id, item_id=body.item_id, action=body.action)
    db.add(action)
    db.commit()
    db.refresh(action)
    return action


@router.get("/saved")
def saved_swipe_items(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Items the user saved (swipe-down or save button), newest first."""
    rows = (
        db.query(SwipeAction, SwipeItem)
        .join(SwipeItem, SwipeItem.id == SwipeAction.item_id)
        .filter(SwipeAction.user_id == user_id, SwipeAction.action == "save")
        .order_by(SwipeAction.created_at.desc())
        .all()
    )
    items = []
    for action, item in rows:
        out = _item_to_out(item).model_dump()
        out["saved_at"] = action.created_at.isoformat() if action.created_at else None
        items.append(out)
    return {"items": items, "total": len(items)}


@router.delete("/saved/{item_id}", status_code=204)
def unsave_swipe_item(
    item_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Remove an item from saved (the swipe record is deleted, so it can reappear)."""
    action = db.query(SwipeAction).filter(
        SwipeAction.user_id == user_id,
        SwipeAction.item_id == item_id,
        SwipeAction.action == "save",
    ).first()
    if not action:
        raise HTTPException(404, "Saved item not found")
    db.delete(action)
    db.commit()


@router.get("/stats", response_model=SwipeStatsOut)
def swipe_stats(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    base = db.query(SwipeAction).filter(SwipeAction.user_id == user_id)
    return SwipeStatsOut(
        total_swipes=base.count(),
        likes=base.filter(SwipeAction.action == "like").count(),
        dislikes=base.filter(SwipeAction.action == "dislike").count(),
        superlikes=base.filter(SwipeAction.action == "superlike").count(),
        saves=base.filter(SwipeAction.action == "save").count(),
    )


@router.post("/seed-polyvore", tags=["dev"])
def seed_polyvore_swipe(
    clear: bool = Query(False, description="remove existing polyvore swipe items first"),
    db: Session = Depends(get_db),
):
    """
    Build the Polyvore swipe deck from images placed under
    data/polyvore_swipe/<gender>/<category>/<file>.jpg (served at
    /ai/polyvore-images/...). One SwipeItem per image, gender-tagged.
    Run scripts/seed_polyvore_swipe.py first to populate the directory.
    """
    import uuid
    from pathlib import Path

    base = Path("data/polyvore_swipe")
    if clear:
        old_ids = [i.id for i in db.query(SwipeItem.id).filter(SwipeItem.source == "polyvore").all()]
        if old_ids:
            db.query(SwipeAction).filter(SwipeAction.item_id.in_(old_ids)).delete(synchronize_session=False)
        db.query(SwipeItem).filter(SwipeItem.source == "polyvore").delete(synchronize_session=False)
        db.commit()

    # Optional sidecar with human names/descriptions (written by the seed script).
    manifest = {}
    mpath = base / "manifest.json"
    if mpath.exists():
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    created = 0
    for gender_dir in base.glob("*"):
        if not gender_dir.is_dir():
            continue
        gender = gender_dir.name  # male | female | unisex
        for img in gender_dir.rglob("*.jpg"):
            rel = img.relative_to(base).as_posix()
            m = manifest.get(rel, {})
            category = m.get("category") or (img.parent.name if img.parent != gender_dir else None)
            item = SwipeItem(
                id=str(uuid.uuid4()),
                name=m.get("name") or f"Polyvore {category or 'item'}",
                description=m.get("description"),
                image_url=f"/ai/polyvore-images/{rel}",
                category=category,
                subcategory=m.get("subcategory"),
                style_tags=json.dumps([t for t in ["polyvore", gender, m.get("subcategory")] if t]),
                source="polyvore",
                gender=gender,
            )
            db.add(item)
            created += 1
    db.commit()
    return {"seeded": created}


@router.post("/seed", tags=["dev"])
def seed_items(count: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)):
    import uuid
    SAMPLES = [
        ("Oversized Blazer", "outerwear", "zara", ["smart-casual"], ["black"], 129.90),
        ("Slim Fit Jeans", "bottoms", "zara", ["casual"], ["indigo"], 49.90),
        ("Cropped Hoodie", "tops", "hm", ["streetwear"], ["grey"], 34.99),
        ("Leather Ankle Boots", "shoes", "zara", ["edgy"], ["black"], 159.00),
        ("Wide Leg Trousers", "bottoms", "hm", ["minimalist"], ["navy"], 44.99),
    ]
    created = 0
    for i in range(count):
        name, cat, brand, tags, colors, price = SAMPLES[i % len(SAMPLES)]
        item = SwipeItem(
            id=str(uuid.uuid4()),
            name=f"{name} #{i+1}",
            image_url=f"https://picsum.photos/seed/{uuid.uuid4().hex[:8]}/400/600",
            category=cat, brand=brand,
            style_tags=json.dumps(tags), colors=json.dumps(colors),
            price=price, source="seed",
        )
        db.add(item)
        created += 1
    db.commit()
    return {"seeded": created}
