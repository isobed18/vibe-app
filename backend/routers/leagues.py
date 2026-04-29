from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from backend.database import get_db

router = APIRouter(prefix="/leagues", tags=["leagues"])

class LeagueCreate(BaseModel):
    name: str
    description: Optional[str] = None
    is_public: bool = True

class LeagueResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    is_public: bool
    invite_code: Optional[str]

@router.post("/", response_model=LeagueResponse)
async def create_league(data: LeagueCreate, db: AsyncSession = Depends(get_db)):
    # Mock implementation for MVP skeleton
    return LeagueResponse(
        id="league_123",
        name=data.name,
        description=data.description,
        is_public=data.is_public,
        invite_code="VIBE2026"
    )

@router.get("/", response_model=List[LeagueResponse])
async def get_leagues(db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return []

@router.post("/{league_id}/join")
async def join_league(league_id: str, db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return {"message": f"Successfully joined league {league_id}"}
