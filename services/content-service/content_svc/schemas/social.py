from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class LikeStatusOut(BaseModel):
    liked: bool
    like_count: int


class CommentOut(BaseModel):
    id: str
    post_id: str
    user_id: str
    username: str
    avatar_url: Optional[str] = None
    text: str
    created_at: datetime

    model_config = {"from_attributes": True}


class CommentCreate(BaseModel):
    text: str


class CommentListOut(BaseModel):
    comments: list[CommentOut]
    total: int
