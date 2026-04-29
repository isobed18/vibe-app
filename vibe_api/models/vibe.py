from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from vibe_api.database import Base


class Vibe(Base):
    __tablename__ = "vibes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    season_id = Column(String, ForeignKey("seasons.id"), nullable=True)
    week_number = Column(Integer, nullable=False)
    prompt_text = Column(String(200), nullable=False)
    emoji = Column(String(20), nullable=True)
    description = Column(Text, nullable=True)
    mood_board_url = Column(String(500), nullable=True)
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    season = relationship("Season", back_populates="vibes")
    posts = relationship("Post", back_populates="vibe")
    matchups = relationship("Matchup", back_populates="vibe")
