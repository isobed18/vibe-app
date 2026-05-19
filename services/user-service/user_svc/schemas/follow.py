from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class FollowOut(BaseModel):
    id: str
    follower_id: str
    following_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PublicProfileOut(BaseModel):
    id: str
    username: str
    avatar_url: Optional[str] = None
    bio: Optional[str] = None
    total_points: int
    xp: int
    level: int
    rank_tier: str
    rank_points: int
    followers_count: int
    following_count: int
    is_following: Optional[bool] = None   # None for own profile
    created_at: datetime

    model_config = {"from_attributes": True}
