from sqlalchemy import Column, String, DateTime, Boolean, ForeignKey, Float, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
import enum
from vibe_api.database import Base


class PostVisibility(str, enum.Enum):
    public = "public"
    league_only = "league_only"


class Post(Base):
    __tablename__ = "posts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    league_id = Column(String, ForeignKey("leagues.id"), nullable=True)
    vibe_id = Column(String, ForeignKey("vibes.id"), nullable=False)
    video_url = Column(String(500), nullable=False)
    thumbnail_url = Column(String(500), nullable=True)
    caption = Column(String(300), nullable=True)
    visibility = Column(Enum(PostVisibility), default=PostVisibility.public, nullable=False)
    avg_rating = Column(Float, default=0.0, nullable=False)
    rating_count = Column(Float, default=0, nullable=False)
    vibe_match_score = Column(Float, nullable=True)  # AI score 0-100
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    author = relationship("User", back_populates="posts")
    league = relationship("League")
    vibe = relationship("Vibe", back_populates="posts")
    ratings = relationship("Rating", back_populates="post")
