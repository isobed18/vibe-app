from sqlalchemy import Column, String, DateTime, Boolean, Float, Enum, ForeignKey, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
import enum
from content_svc.database import Base


class PostVisibility(str, enum.Enum):
    public = "public"
    league_only = "league_only"
    followers = "followers"   # visible only to the author's followers
    private = "private"       # visible only to the author
    queued = "queued"         # ranked post waiting for a match — hidden everywhere


class Post(Base):
    __tablename__ = "posts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # user_id, league_id are cross-service references — no FK constraint
    user_id = Column(String, nullable=False, index=True)
    league_id = Column(String, nullable=True, index=True)
    # vibe_id references vibes table in the SAME service when attached.
    # Freestyle posts can be shared without a vibe.
    vibe_id = Column(String, ForeignKey("vibes.id"), nullable=True, index=True)
    video_url = Column(String(500), nullable=False)
    thumbnail_url = Column(String(500), nullable=True)
    caption = Column(String(300), nullable=True)
    visibility = Column(Enum(PostVisibility), default=PostVisibility.public, nullable=False)
    # Ranked (weekly-vibe ladder) posts are special: queued until matched, then
    # forced public forever — their visibility can never be changed by the user.
    is_ranked = Column(Boolean, default=False, nullable=False)
    avg_rating = Column(Float, default=0.0, nullable=False)
    rating_count = Column(Float, default=0, nullable=False)
    vibe_match_score = Column(Float, nullable=True)  # AI score 0-100
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Composite index for the discovery feed: WHERE visibility=? AND is_active=?
    # ORDER BY created_at DESC. Lets SQLite satisfy filter+sort from one index.
    __table_args__ = (
        Index("ix_posts_feed", "visibility", "is_active", "created_at"),
    )

    vibe = relationship("Vibe", back_populates="posts")
    ratings = relationship("Rating", back_populates="post")
