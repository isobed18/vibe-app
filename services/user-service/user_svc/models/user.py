from sqlalchemy import Column, String, Integer, DateTime, Date, Boolean, Text, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
import enum
from user_svc.database import Base


class RankTier(str, enum.Enum):
    iron = "iron"
    bronze = "bronze"
    silver = "silver"
    gold = "gold"
    platinum = "platinum"
    diamond = "diamond"


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    avatar_url = Column(String(500), nullable=True)
    bio = Column(Text, nullable=True)
    total_points = Column(Integer, default=0, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # XP & Level system
    xp = Column(Integer, default=0, nullable=False, index=True)
    level = Column(Integer, default=1, nullable=False)

    # Rank system (separate from XP/level)
    rank_tier = Column(Enum(RankTier), default=RankTier.iron, nullable=False)
    # Indexed: leaderboard sorts by rank_points/xp descending.
    rank_points = Column(Integer, default=0, nullable=False, index=True)

    # Social graph counts (denormalized for fast reads)
    followers_count = Column(Integer, default=0, nullable=False)
    following_count = Column(Integer, default=0, nullable=False)

    # Push notifications
    push_token = Column(String(500), nullable=True)

    # Daily engagement streak
    current_streak = Column(Integer, default=0, nullable=False)
    longest_streak = Column(Integer, default=0, nullable=False)
    last_active_date = Column(Date, nullable=True)

    # Lifetime achievement counters (denormalized; updated on award events)
    posts_count = Column(Integer, default=0, nullable=False)
    battle_wins = Column(Integer, default=0, nullable=False)

    notifications = relationship("Notification", back_populates="user", foreign_keys="Notification.user_id")
    followers = relationship("UserFollow", back_populates="following", foreign_keys="UserFollow.following_id")
    following = relationship("UserFollow", back_populates="follower", foreign_keys="UserFollow.follower_id")
    achievements = relationship("UserAchievement", back_populates="user", foreign_keys="UserAchievement.user_id")
