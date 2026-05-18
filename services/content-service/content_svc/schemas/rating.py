from pydantic import BaseModel, field_validator
from datetime import datetime


class RatingCreate(BaseModel):
    post_id: str
    score: int

    @field_validator("score")
    @classmethod
    def score_valid(cls, v):
        if v < 1 or v > 5:
            raise ValueError("Score must be between 1 and 5")
        return v


class RatingOut(BaseModel):
    id: str
    rater_id: str
    post_id: str
    score: int
    created_at: datetime

    model_config = {"from_attributes": True}
