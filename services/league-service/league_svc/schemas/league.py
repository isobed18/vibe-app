from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from league_svc.models.league import LeagueType, SeasonStatus


class SeasonCreate(BaseModel):
    name: str
    start_date: datetime
    end_date: datetime


class SeasonOut(BaseModel):
    id: str
    name: str
    start_date: datetime
    end_date: datetime
    status: SeasonStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class LeagueCreate(BaseModel):
    name: str
    description: Optional[str] = None
    league_type: LeagueType = LeagueType.public
    max_members: int = 20
    season_id: Optional[str] = None


class LeagueOut(BaseModel):
    id: str
    name: str
    description: Optional[str]
    league_type: LeagueType
    join_code: Optional[str]
    max_members: int
    is_active: bool
    is_rank_league: bool = False
    rank_tier_requirement: Optional[str] = None
    member_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class LeagueMemberOut(BaseModel):
    user_id: str
    username: str
    avatar_url: Optional[str]
    points: int
    rank: Optional[int]
    wins: int
    losses: int
    xp_earned: int = 0
    rank_tier: Optional[str] = None   # user's global rank tier

    model_config = {"from_attributes": True}


class LeagueDetailOut(LeagueOut):
    members: List[LeagueMemberOut] = []


class MatchupOut(BaseModel):
    id: str
    league_id: str
    vibe_id: str
    challenger_id: str
    challenger_username: str
    opponent_id: str
    opponent_username: str
    winner_id: Optional[str]
    status: str = "pending"
    challenger_post_id: Optional[str] = None
    opponent_post_id: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime]

    model_config = {"from_attributes": True}


class AttachPostRequest(BaseModel):
    league_id: str
    vibe_id: str
    user_id: str
    post_id: str


class AttachPostOut(BaseModel):
    matchup_id: str
    side: str
    status: str
    challenger_post_id: Optional[str] = None
    opponent_post_id: Optional[str] = None
