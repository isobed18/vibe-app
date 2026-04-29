"""Swipe feed & actions — style preference collection mini-game."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from vibe_api.database import get_db
from vibe_api.core.auth import get_current_user
from vibe_api.models.user import User
from vibe_api.models.swipe import SwipeItem, SwipeAction
from vibe_api.schemas.swipe import (
    SwipeRequest, SwipeItemOut, SwipeFeedOut,
    SwipeActionOut, SwipeStatsOut,
)

router = APIRouter(prefix="/swipe", tags=["swipe"])


def _item_to_out(item: SwipeItem) -> SwipeItemOut:
    """Convert DB model to response, parsing JSON fields."""
    style_tags = None
    if item.style_tags:
        try:
            style_tags = json.loads(item.style_tags)
        except (json.JSONDecodeError, TypeError):
            style_tags = []

    colors = None
    if item.colors:
        try:
            colors = json.loads(item.colors)
        except (json.JSONDecodeError, TypeError):
            colors = []

    return SwipeItemOut(
        id=item.id,
        name=item.name,
        image_url=item.image_url,
        category=item.category,
        subcategory=item.subcategory,
        brand=item.brand,
        style_tags=style_tags,
        colors=colors,
        pattern=item.pattern,
        season=item.season,
        formality=item.formality,
        price=item.price,
    )


# ── GET /swipe/feed ───────────────────────────────────────────────────
@router.get("/feed", response_model=SwipeFeedOut)
def swipe_feed(
    limit: int = Query(20, ge=1, le=50),
    category: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return items the user has NOT swiped yet."""
    # IDs already swiped by this user
    swiped_ids = (
        db.query(SwipeAction.item_id)
        .filter(SwipeAction.user_id == user.id)
        .subquery()
    )

    query = db.query(SwipeItem).filter(SwipeItem.id.notin_(swiped_ids))

    if category:
        query = query.filter(SwipeItem.category == category)

    total_remaining = query.count()
    items = query.order_by(func.random()).limit(limit).all()

    return SwipeFeedOut(
        items=[_item_to_out(i) for i in items],
        remaining=total_remaining,
    )


# ── POST /swipe ───────────────────────────────────────────────────────
@router.post("/", response_model=SwipeActionOut)
def swipe(
    body: SwipeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Record a swipe action (like / dislike / superlike / save)."""
    if body.action not in ("like", "dislike", "superlike", "save"):
        raise HTTPException(400, "action must be like|dislike|superlike|save")

    # Check item exists
    item = db.query(SwipeItem).filter(SwipeItem.id == body.item_id).first()
    if not item:
        raise HTTPException(404, "Item not found")

    # Prevent duplicate swipe
    existing = (
        db.query(SwipeAction)
        .filter(SwipeAction.user_id == user.id, SwipeAction.item_id == body.item_id)
        .first()
    )
    if existing:
        raise HTTPException(409, "Already swiped this item")

    action = SwipeAction(
        user_id=user.id,
        item_id=body.item_id,
        action=body.action,
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    return action


# ── GET /swipe/stats ──────────────────────────────────────────────────
@router.get("/stats", response_model=SwipeStatsOut)
def swipe_stats(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """User's swipe statistics."""
    base = db.query(SwipeAction).filter(SwipeAction.user_id == user.id)
    total = base.count()
    likes = base.filter(SwipeAction.action == "like").count()
    dislikes = base.filter(SwipeAction.action == "dislike").count()
    superlikes = base.filter(SwipeAction.action == "superlike").count()
    saves = base.filter(SwipeAction.action == "save").count()

    return SwipeStatsOut(
        total_swipes=total,
        likes=likes,
        dislikes=dislikes,
        superlikes=superlikes,
        saves=saves,
    )


# ── POST /swipe/seed (dev helper) ────────────────────────────────────
@router.post("/seed", tags=["dev"])
def seed_items(
    count: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Seed fake swipe items for development/testing.
    In production, items come from the pipeline scraper.
    """
    import uuid

    sample_items = [
        ("Oversized Blazer", "outerwear", "zara", ["smart-casual", "office"], ["black"], "solid", 129.90),
        ("Slim Fit Jeans", "bottoms", "zara", ["casual", "streetwear"], ["indigo"], "solid", 49.90),
        ("Cropped Hoodie", "tops", "hm", ["streetwear", "athleisure"], ["grey"], "solid", 34.99),
        ("Pleated Midi Skirt", "bottoms", "zara", ["smart-casual", "office"], ["beige"], "solid", 69.90),
        ("Leather Ankle Boots", "shoes", "zara", ["edgy", "smart-casual"], ["black"], "solid", 159.00),
        ("Denim Jacket", "outerwear", "hm", ["casual", "layering"], ["blue"], "solid", 59.99),
        ("Satin Slip Dress", "dresses", "zara", ["party", "date-night"], ["burgundy"], "solid", 89.90),
        ("Wide Leg Trousers", "bottoms", "hm", ["minimalist", "office"], ["navy"], "solid", 44.99),
        ("Chunky Sneakers", "shoes", "zara", ["streetwear", "athleisure"], ["white", "black"], "solid", 99.90),
        ("Turtleneck Sweater", "tops", "hm", ["smart-casual", "minimalist"], ["cream"], "solid", 39.99),
        ("Cargo Pants", "bottoms", "zara", ["streetwear", "casual"], ["olive"], "solid", 59.90),
        ("Platform Sandals", "shoes", "hm", ["casual", "boho"], ["tan"], "solid", 49.99),
        ("Wrap Blouse", "tops", "zara", ["office", "smart-casual"], ["white"], "solid", 45.90),
        ("Track Pants", "bottoms", "hm", ["athleisure", "streetwear"], ["black"], "striped", 29.99),
        ("Mini Crossbody Bag", "bags", "zara", ["casual", "streetwear"], ["black"], "solid", 35.90),
        ("Puffer Vest", "outerwear", "hm", ["casual", "layering"], ["olive"], "solid", 54.99),
        ("Linen Shirt", "tops", "zara", ["casual", "boho"], ["white"], "solid", 39.90),
        ("Knit Midi Dress", "dresses", "hm", ["smart-casual", "minimalist"], ["camel"], "solid", 49.99),
        ("Chelsea Boots", "shoes", "zara", ["smart-casual", "edgy"], ["brown"], "solid", 129.00),
        ("Oversized T-Shirt", "tops", "hm", ["streetwear", "casual"], ["black"], "solid", 14.99),
    ]

    created = 0
    for i in range(count):
        idx = i % len(sample_items)
        name, cat, brand, tags, colors, pattern, price = sample_items[idx]

        item = SwipeItem(
            id=str(uuid.uuid4()),
            name=f"{name} #{i+1}",
            image_url=f"https://picsum.photos/seed/{uuid.uuid4().hex[:8]}/400/600",
            category=cat,
            brand=brand,
            style_tags=json.dumps(tags),
            colors=json.dumps(colors),
            pattern=pattern,
            price=price,
            source="seed",
        )
        db.add(item)
        created += 1

    db.commit()
    return {"seeded": created}
