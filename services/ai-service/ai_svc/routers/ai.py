"""AI recommendation endpoints."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import Optional

from ai_svc.database import get_db
from ai_svc.core.auth import get_current_user_id
from ai_svc.models.swipe import SwipeAction, SwipeItem
import json

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/style-profile")
def style_profile(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Returns a style profile based on the user's swipe history.
    """
    liked = (
        db.query(SwipeAction)
        .filter(SwipeAction.user_id == user_id, SwipeAction.action.in_(["like", "superlike", "save"]))
        .all()
    )
    if not liked:
        return {"style_tags": [], "top_categories": [], "favorite_brands": [], "total_likes": 0}

    tag_counts: dict = {}
    cat_counts: dict = {}
    brand_counts: dict = {}

    for action in liked:
        item = db.query(SwipeItem).filter(SwipeItem.id == action.item_id).first()
        if not item:
            continue
        if item.category:
            cat_counts[item.category] = cat_counts.get(item.category, 0) + 1
        if item.brand:
            brand_counts[item.brand] = brand_counts.get(item.brand, 0) + 1
        if item.style_tags:
            try:
                for tag in json.loads(item.style_tags):
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
            except Exception:
                pass

    return {
        "style_tags": sorted(tag_counts, key=tag_counts.get, reverse=True)[:10],
        "top_categories": sorted(cat_counts, key=cat_counts.get, reverse=True)[:5],
        "favorite_brands": sorted(brand_counts, key=brand_counts.get, reverse=True)[:5],
        "total_likes": len(liked),
    }


@router.get("/recommendations")
def recommendations(
    limit: int = Query(10, ge=1, le=30),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Simple content-based recommendation:
    find items with style tags matching the user's profile.
    """
    liked_ids = {
        a.item_id for a in db.query(SwipeAction).filter(
            SwipeAction.user_id == user_id,
            SwipeAction.action.in_(["like", "superlike", "save"]),
        ).all()
    }
    all_swiped = {
        a.item_id for a in db.query(SwipeAction).filter(SwipeAction.user_id == user_id).all()
    }

    if not liked_ids:
        # No history — return random items not yet swiped
        from sqlalchemy import func
        items = (
            db.query(SwipeItem)
            .filter(SwipeItem.id.notin_(all_swiped))
            .order_by(func.random())
            .limit(limit)
            .all()
        )
        return [{"id": i.id, "name": i.name, "image_url": i.image_url, "score": 0.5} for i in items]

    # Collect liked tags
    liked_tags: set = set()
    for item_id in liked_ids:
        item = db.query(SwipeItem).filter(SwipeItem.id == item_id).first()
        if item and item.style_tags:
            try:
                liked_tags.update(json.loads(item.style_tags))
            except Exception:
                pass

    # Score unswiped items
    candidates = db.query(SwipeItem).filter(SwipeItem.id.notin_(all_swiped)).all()
    scored = []
    for item in candidates:
        item_tags: set = set()
        if item.style_tags:
            try:
                item_tags = set(json.loads(item.style_tags))
            except Exception:
                pass
        overlap = len(liked_tags & item_tags)
        score = overlap / max(len(liked_tags | item_tags), 1)
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"id": i.id, "name": i.name, "image_url": i.image_url, "category": i.category, "score": round(s, 3)}
        for s, i in scored[:limit]
    ]
