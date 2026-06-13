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
    master = "master"
    grandmaster = "grandmaster"


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    avatar_url = Column(String(500), nullable=True)
    bio = Column(Text, nullable=True)
    # "male" | "female" | None — used to gender-filter Polyvore recommendations.
    gender = Column(String(10), nullable=True)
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
    # MMR mechanics: promo_active means the user is in a promotion match
    # (next ranked win promotes them, a loss sets them back). rank_shield is
    # the number of post-promotion games protected from demotion.
    promo_active = Column(Boolean, default=False, nullable=False)
    rank_shield = Column(Integer, default=0, nullable=False)
    # MMR dodge tracking: consecutive ranked-duel declines + when the last one
    # happened. Escalating RP penalties; the counter decays after a clean
    # streak whose length scales with how badly the user has been dodging.
    ranked_declines = Column(Integer, default=0, nullable=False)
    last_decline_at = Column(DateTime(timezone=True), nullable=True)

    # Social graph counts (denormalized for fast reads)
    followers_count = Column(Integer, default=0, nullable=False)
    following_count = Column(Integer, default=0, nullable=False)

    # Push notifications
    push_token = Column(String(500), nullable=True)

    # Daily engagement streak (login / app open)
    current_streak = Column(Integer, default=0, nullable=False)
    longest_streak = Column(Integer, default=0, nullable=False)
    last_active_date = Column(Date, nullable=True)

    # Daily Battle participation streak (separate from post / login streaks)
    battle_streak = Column(Integer, default=0, nullable=False)
    longest_battle_streak = Column(Integer, default=0, nullable=False)
    last_battle_date = Column(Date, nullable=True)

    # Daily OUTFIT-POST streak (separate from the login streak above). Posting
    # an outfit each day keeps it alive; up to 2 misses/week are auto-"saved"
    # (frozen) so the streak survives. The weekly mask powers the 7-fire UI.
    post_streak = Column(Integer, default=0, nullable=False)
    longest_post_streak = Column(Integer, default=0, nullable=False)
    last_post_date = Column(Date, nullable=True)
    # ISO week key like "2026-W22"; resets the per-week save budget + mask.
    streak_week_key = Column(String(8), nullable=True)
    # 7 chars Mon..Sun: 'P' posted, 'F' frozen (save used), '-' nothing yet.
    streak_week_mask = Column(String(7), default="-------", nullable=False)
    # Saves consumed in the current ISO week (max 2).
    streak_saves_used = Column(Integer, default=0, nullable=False)

    # Lifetime achievement counters (denormalized; updated on award events)
    posts_count = Column(Integer, default=0, nullable=False)
    battle_wins = Column(Integer, default=0, nullable=False)
    # Wins specifically on the weekly vibe (drives weekly-warrior badges)
    weekly_battle_wins = Column(Integer, default=0, nullable=False)
    # Last ranked-battle activity — drives inactivity rank decay.
    last_ranked_at = Column(DateTime(timezone=True), nullable=True)

    notifications = relationship("Notification", back_populates="user", foreign_keys="Notification.user_id")
    followers = relationship("UserFollow", back_populates="following", foreign_keys="UserFollow.following_id")
    following = relationship("UserFollow", back_populates="follower", foreign_keys="UserFollow.follower_id")
    achievements = relationship("UserAchievement", back_populates="user", foreign_keys="UserAchievement.user_id")
