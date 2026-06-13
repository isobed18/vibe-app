from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from content_svc.models.post import PostVisibility


class PostCreate(BaseModel):
    vibe_id: Optional[str] = None
    league_id: Optional[str] = None
    caption: Optional[str] = None
    visibility: PostVisibility = PostVisibility.public


class PostOut(BaseModel):
    id: str
    user_id: str
    username: str
    avatar_url: Optional[str]
    league_id: Optional[str]
    vibe_id: Optional[str]
    vibe_prompt: Optional[str] = None
    vibe_emoji: Optional[str]
    video_url: str
    thumbnail_url: Optional[str]
    caption: Optional[str]
    visibility: PostVisibility
    avg_rating: float
    rating_count: int
    vibe_match_score: Optional[float]
    created_at: datetime
    user_rating: Optional[int] = None  # current user's rating if they rated
    like_count: int = 0
    user_liked: bool = False
    comment_count: int = 0
    is_following: Optional[bool] = None
    # Instant-feedback payload returned ONLY on post creation: streak/XP/badge
    # rewards from user-service so the client can celebrate immediately.
    engagement: Optional[dict] = None
    # Ranked ladder entry flag + the queue result returned on creation
    # ({status: matched|waiting, matchup_id?}) so the client can react instantly.
    is_ranked: bool = False
    ranked: Optional[dict] = None

    model_config = {"from_attributes": True}


class PostFeedPage(BaseModel):
    posts: list[PostOut]
    total: int
    page: int
    has_more: bool
