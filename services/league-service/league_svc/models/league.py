from sqlalchemy import Column, String, Integer, DateTime, Boolean, ForeignKey, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
import enum
from league_svc.database import Base


class LeagueType(str, enum.Enum):
    public = "public"
    private = "private"


class SeasonStatus(str, enum.Enum):
    upcoming = "upcoming"
    active = "active"
    completed = "completed"


class MatchupStatus(str, enum.Enum):
    pending = "pending"     # matched, waiting for BOTH players' approval
    active = "active"       # both approved -> public, voting open
    resolved = "resolved"
    declined = "declined"   # one side refused — penalty applied to them


class Season(Base):
    __tablename__ = "seasons"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(100), nullable=False)
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=False)
    status = Column(Enum(SeasonStatus), default=SeasonStatus.upcoming, nullable=False)
    rank_leagues_created = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    leagues = relationship("League", back_populates="season")


class League(Base):
    __tablename__ = "leagues"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(100), nullable=False)
    description = Column(String(500), nullable=True)
    # Cross-service: no FK constraint, just store the ID string
    creator_id = Column(String, nullable=False)
    season_id = Column(String, ForeignKey("seasons.id"), nullable=True)
    league_type = Column(Enum(LeagueType), default=LeagueType.public, nullable=False)
    join_code = Column(String(8), unique=True, nullable=True)
    max_members = Column(Integer, default=20, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    # Rank-tier auto leagues
    is_rank_league = Column(Boolean, default=False, nullable=False)
    rank_tier_requirement = Column(String(20), nullable=True)  # "iron","bronze",etc.
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    season = relationship("Season", back_populates="leagues")
    members = relationship("LeagueMember", back_populates="league")
    matchups = relationship("Matchup", back_populates="league")


class LeagueMember(Base):
    __tablename__ = "league_members"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    league_id = Column(String, ForeignKey("leagues.id"), nullable=False)
    # Cross-service: no FK constraint
    user_id = Column(String, nullable=False)
    points = Column(Integer, default=0, nullable=False)
    rank = Column(Integer, nullable=True)
    wins = Column(Integer, default=0, nullable=False)
    losses = Column(Integer, default=0, nullable=False)
    joined_at = Column(DateTime(timezone=True), server_default=func.now())
    # Season-end rewards tracking
    season_final_rank = Column(Integer, nullable=True)
    xp_earned = Column(Integer, default=0, nullable=False)
    reward_claimed = Column(Boolean, default=False, nullable=False)

    league = relationship("League", back_populates="members")


class Matchup(Base):
    __tablename__ = "matchups"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    league_id = Column(String, ForeignKey("leagues.id"), nullable=False)
    # Cross-service IDs: no FK constraints
    vibe_id = Column(String, nullable=False)
    challenger_id = Column(String, nullable=False)
    opponent_id = Column(String, nullable=False)
    winner_id = Column(String, nullable=True)
    # Explicit post references for battle feed (cross-service)
    challenger_post_id = Column(String, nullable=True)
    opponent_post_id = Column(String, nullable=True)
    # Battle lifecycle
    status = Column(Enum(MatchupStatus), default=MatchupStatus.pending, nullable=False)
    # Dual-approval: a VS goes public only after BOTH sides consent. Until then
    # neither player can see the other's video and both may replace their own.
    challenger_approved = Column(Boolean, default=False, nullable=False)
    opponent_approved = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    league = relationship("League", back_populates="matchups")


class QueueStatus(str, enum.Enum):
    waiting = "waiting"
    matched = "matched"
    expired = "expired"


class RankedQueueEntry(Base):
    __tablename__ = "ranked_queue"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False)
    vibe_id = Column(String, nullable=False)
    post_id = Column(String, nullable=False)
    rank_points = Column(Integer, default=0, nullable=False)
    status = Column(Enum(QueueStatus), default=QueueStatus.waiting, nullable=False)
    joined_at = Column(DateTime(timezone=True), server_default=func.now())

