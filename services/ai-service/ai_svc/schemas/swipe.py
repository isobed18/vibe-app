from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class SwipeRequest(BaseModel):
    item_id: str
    action: str  # like | dislike | superlike | save


class SwipeItemOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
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
    gender: Optional[str] = None

    model_config = {"from_attributes": True}


class SwipeFeedOut(BaseModel):
    items: list[SwipeItemOut]
    remaining: int


class SwipeActionOut(BaseModel):
    id: str
    item_id: str
    action: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SwipeStatsOut(BaseModel):
    total_swipes: int
    likes: int
    dislikes: int
    superlikes: int
    saves: int
