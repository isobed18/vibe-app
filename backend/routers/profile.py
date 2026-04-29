from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from backend.database import get_db

router = APIRouter(prefix="/profile", tags=["profile"])

class UserProfileStats(BaseModel):
    id: str
    username: str
    leagues_won: int
    total_votes_received: int
    avatar: Optional[str]

@router.get("/me", response_model=UserProfileStats)
async def get_my_profile(db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return UserProfileStats(
        id="me_123",
        username="current_user",
        leagues_won=3,
        total_votes_received=154,
        avatar="https://i.pravatar.cc/150?u=me_123"
    )

@router.get("/{user_id}", response_model=UserProfileStats)
async def get_user_profile(user_id: str, db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return UserProfileStats(
        id=user_id,
        username=f"user_{user_id}",
        leagues_won=0,
        total_votes_received=12,
        avatar=f"https://i.pravatar.cc/150?u={user_id}"
    )
