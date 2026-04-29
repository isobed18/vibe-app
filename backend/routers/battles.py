from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from backend.database import get_db

router = APIRouter(prefix="/battles", tags=["battles"])

class BattleResponse(BaseModel):
    id: str
    league_id: str
    user1_id: str
    user2_id: str
    vibe_prompt: str
    status: str

@router.get("/{battle_id}", response_model=BattleResponse)
async def get_battle(battle_id: str, db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return BattleResponse(
        id=battle_id,
        league_id="league_123",
        user1_id="u1",
        user2_id="u2",
        vibe_prompt="Y2K Cyberpunk",
        status="active"
    )

@router.post("/{battle_id}/submit-video")
async def submit_video(battle_id: str, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return {"message": "Video uploaded successfully", "video_url": f"https://cdn.example.com/{file.filename}"}

class VoteRequest(BaseModel):
    voted_for_user_id: str

@router.post("/{battle_id}/vote")
async def vote_battle(battle_id: str, req: VoteRequest, db: AsyncSession = Depends(get_db)):
    # Mock implementation
    return {"message": "Vote recorded."}
