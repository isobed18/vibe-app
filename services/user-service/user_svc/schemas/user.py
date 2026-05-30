from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional
from datetime import datetime


class UserRegister(BaseModel):
    username: str
    email: EmailStr
    password: str

    @field_validator("username")
    @classmethod
    def username_valid(cls, v):
        if len(v) < 3 or len(v) > 50:
            raise ValueError("Username must be 3-50 characters")
        if not v.replace("_", "").replace(".", "").isalnum():
            raise ValueError("Username can only contain letters, numbers, underscores, dots")
        return v

    @field_validator("password")
    @classmethod
    def password_valid(cls, v):
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserUpdate(BaseModel):
    bio: Optional[str] = None
    avatar_url: Optional[str] = None


class UserOut(BaseModel):
    id: str
    username: str
    email: str
    avatar_url: Optional[str]
    bio: Optional[str]
    total_points: int
    xp: int = 0
    level: int = 1
    rank_tier: str = "iron"
    rank_points: int = 0
    followers_count: int = 0
    following_count: int = 0
    current_streak: int = 0
    longest_streak: int = 0
    post_streak: int = 0
    longest_post_streak: int = 0
    battle_streak: int = 0
    longest_battle_streak: int = 0
    battle_wins: int = 0
    weekly_battle_wins: int = 0
    posts_count: int = 0
    is_admin: bool
    created_at: datetime

    model_config = {"from_attributes": True}

    def model_post_init(self, __context):
        # Normalize Enum to string
        if hasattr(self.rank_tier, 'value'):
            object.__setattr__(self, 'rank_tier', self.rank_tier.value)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
