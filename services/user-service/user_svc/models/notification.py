from sqlalchemy import Column, String, DateTime, Boolean, Text, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from user_svc.database import Base


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    type = Column(String(50), nullable=False)
    # Types: "new_follower" | "matchup_resolved" | "battle_update" | "season_reward"
    #      | "rank_change" | "achievement_unlocked" | "post_like" | "post_comment" | "post_rating"
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=True)
    related_id = Column(String, nullable=True)   # matchup_id, user_id, league_id...
    is_read = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="notifications", foreign_keys=[user_id])
