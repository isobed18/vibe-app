from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class VibeCreate(BaseModel):
    season_id: Optional[str] = None
    week_number: int
    prompt_text: str
    emoji: Optional[str] = None
    description: Optional[str] = None
    mood_board_url: Optional[str] = None
    start_at: datetime
    end_at: datetime


class VibeOut(BaseModel):
    id: str
    season_id: Optional[str]
    week_number: int
    prompt_text: str
    emoji: Optional[str]
    description: Optional[str]
    mood_board_url: Optional[str]
    start_at: datetime
    end_at: datetime
    is_active: bool = False
    hours_remaining: Optional[float] = None

    model_config = {"from_attributes": True}
