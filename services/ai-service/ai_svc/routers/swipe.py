"""Swipe feed & actions."""
from __future__ import annotations
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_svc.database import get_db
from ai_svc.core.auth import get_current_user_id
from ai_svc.models.swipe import SwipeItem, SwipeAction
from ai_svc.schemas.swipe import SwipeRequest, SwipeItemOut, SwipeFeedOut, SwipeActionOut, SwipeStatsOut

router = APIRouter(prefix="/swipe", tags=["swipe"])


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
        id=item.id, name=item.name, image_url=item.image_url,
        category=item.category, subcategory=item.subcategory, brand=item.brand,
        style_tags=style_tags, colors=colors, pattern=item.pattern,
        season=item.season, formality=item.formality, price=item.price,
    )


@router.get("/feed", response_model=SwipeFeedOut)
def swipe_feed(
    limit: int = Query(20, ge=1, le=50),
    category: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    swiped_ids = select(SwipeAction.item_id).where(SwipeAction.user_id == user_id)
    q = db.query(SwipeItem).filter(SwipeItem.id.notin_(swiped_ids))
    if db.query(SwipeItem.id).filter(SwipeItem.source == "style_dataset").first():
        q = q.filter(SwipeItem.source == "style_dataset")
    if category:
        q = q.filter(SwipeItem.category == category)
    total_remaining = q.count()
    items = q.order_by(func.random()).limit(limit).all()
    return SwipeFeedOut(items=[_item_to_out(i) for i in items], remaining=total_remaining)


@router.post("", response_model=SwipeActionOut)
@router.post("/", response_model=SwipeActionOut)
def swipe(
    body: SwipeRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    if body.action not in ("like", "dislike", "superlike", "save"):
        raise HTTPException(400, "action must be like|dislike|superlike|save")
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
