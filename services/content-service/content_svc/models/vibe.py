from sqlalchemy import Column, String, Integer, DateTime, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from content_svc.database import Base


class Vibe(Base):
    __tablename__ = "vibes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # season_id is a plain String column — no FK constraint (cross-service reference)
    season_id = Column(String, nullable=True)
    week_number = Column(Integer, nullable=False)
    prompt_text = Column(String(200), nullable=False)
    emoji = Column(String(20), nullable=True)
    description = Column(Text, nullable=True)
    mood_board_url = Column(String(500), nullable=True)
    # "weekly" = the official ranked vibe (admin-only). "custom" = a private
    # prompt for friend challenges — NEVER returned by /vibes/current.
    kind = Column(String(10), default="weekly", nullable=False)
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    posts = relationship("Post", back_populates="vibe")
