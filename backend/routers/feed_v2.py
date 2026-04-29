from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from backend.database import get_db
from backend.models.battle import Battle, VibePrompt
from backend.models.league import League
from backend.models.vote import Vote

router = APIRouter(prefix="/feed_v2", tags=["feed"])

class FeedItem(BaseModel):
    battle_id: str
    league_name: str
    vibe_prompt: str
    status: str
    vote_count: int
    trending_score: float

@router.get("/trending", response_model=List[FeedItem])
async def get_trending_feed(limit: int = 10, db: AsyncSession = Depends(get_db)):
    """
    Returns active public battles sorted by a gravity-based trending score.
    Trending score = (vote_count) / (hours_since_creation + 2)^1.5
    """
    # Build query to get battles, associated vote count, league name, and prompt
    # In a full implementation, we group by battle ID and calculate score
    # For now, we fetch recent active public battles and do scoring in memory
    
    query = (
        select(Battle, League.name, VibePrompt.prompt_text, func.count(Vote.id).label("vote_count"))
        .join(League, Battle.league_id == League.id)
        .join(VibePrompt, Battle.vibe_prompt_id == VibePrompt.id)
        .outerjoin(Vote, Battle.id == Vote.battle_id)
        .where(Battle.status == "active")
        .where(League.is_public == True)
        .group_by(Battle.id, League.name, VibePrompt.prompt_text)
        .order_by(desc(Battle.created_at))
        .limit(50) # Fetch top recent and re-sort by gravity
    )
    
    result = await db.execute(query)
    rows = result.all()
    
    feed_items = []
    now = datetime.utcnow()
    
    for battle, league_name, vibe_prompt, vote_count in rows:
        # Calculate gravity score
        hours_old = max((now - battle.created_at).total_seconds() / 3600, 0)
        # Reddit-style hot algorithm simplified
        score = vote_count / ((hours_old + 2) ** 1.5)
        
        feed_items.append(FeedItem(
            battle_id=battle.id,
            league_name=league_name,
            vibe_prompt=vibe_prompt,
            status=battle.status,
            vote_count=vote_count,
            trending_score=round(score, 4)
        ))
    
    # Sort by score descending
    feed_items.sort(key=lambda x: x.trending_score, reverse=True)
    return feed_items[:limit]

@router.get("/", response_model=List[FeedItem])
async def get_feed(db: AsyncSession = Depends(get_db)):
    # Fallback default feed
    return await get_trending_feed(limit=10, db=db)
