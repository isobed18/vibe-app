"""Pydantic schemas for swipe endpoints."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


# ── Request ────────────────────────────────────────────────────────────
class SwipeRequest(BaseModel):
    item_id: str
    action: str  # like | dislike | superlike | save


# ── Response ───────────────────────────────────────────────────────────
class SwipeItemOut(BaseModel):
    id: str
    name: str
    image_url: str
    category: Optional[str] = None
    subcategory: Optional[str] = None
    brand: Optional[str] = None
    style_tags: Optional[list[str]] = None
    colors: Optional[list[str]] = None
    pattern: Optional[str] = None
    season: Optional[str] = None
    formality: Optional[float] = None
    price: Optional[float] = None

    class Config:
        from_attributes = True


class SwipeFeedOut(BaseModel):
    items: list[SwipeItemOut]
    remaining: int  # how many unswiped items are left


class SwipeActionOut(BaseModel):
    id: str
    item_id: str
    action: str
    created_at: datetime

    class Config:
        from_attributes = True


class SwipeStatsOut(BaseModel):
    total_swipes: int
    likes: int
    dislikes: int
    superlikes: int
    saves: int
