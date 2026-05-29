from sqlalchemy import Column, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from user_svc.database import Base


class UserAchievement(Base):
    """
    A single unlocked achievement for a user.

    The achievement *catalog* (titles, descriptions, criteria) lives in code
    (core/achievements.py) — only the unlock event is persisted here. This keeps
    the catalog easy to evolve without DB migrations while still recording each
    user's progress permanently.
    """
    __tablename__ = "user_achievements"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    code = Column(String(50), nullable=False)   # matches a key in ACHIEVEMENTS
    unlocked_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("user_id", "code", name="uq_user_achievement"),)

    user = relationship("User", back_populates="achievements", foreign_keys=[user_id])
