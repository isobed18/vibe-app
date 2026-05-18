from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class BattlePostOut(BaseModel):
    id: str
    user_id: str
    username: str
    avatar_url: Optional[str] = None
    video_url: str
    thumbnail_url: Optional[str] = None
    caption: Optional[str] = None
    avg_rating: float
    rating_count: int
    vibe_match_score: Optional[float] = None
    created_at: datetime
    user_rating: Optional[int] = None   # current user's own rating on this post

    model_config = {"from_attributes": True}


class BattleOut(BaseModel):
    matchup_id: str
    league_id: str
    league_name: Optional[str] = None
    vibe_id: str
    vibe_prompt: Optional[str] = None
    vibe_emoji: Optional[str] = None
    status: str
    challenger_post: Optional[BattlePostOut] = None
    opponent_post: Optional[BattlePostOut] = None
    winner_id: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class BattleListOut(BaseModel):
    battles: list[BattleOut]
    total: int
