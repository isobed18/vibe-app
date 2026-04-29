"""Swipe minigame models — style preference collection."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Enum as SAEnum, Text
from sqlalchemy.orm import relationship
from vibe_api.database import Base


class SwipeItem(Base):
    """A fashion item that can be shown in the swipe feed.

    Items come from two sources:
      1. Brand scrapes (pipeline/scraper) — source='scraped'
      2. User wardrobe uploads            — source='user'
    """
    __tablename__ = "swipe_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    image_url = Column(String, nullable=False)
    category = Column(String, nullable=True)          # tops, bottoms, shoes …
    subcategory = Column(String, nullable=True)        # e.g. "oversized blazer"
    brand = Column(String, nullable=True)
    style_tags = Column(Text, nullable=True)           # JSON-encoded list
    colors = Column(Text, nullable=True)               # JSON-encoded list
    pattern = Column(String, nullable=True)
    season = Column(String, nullable=True)
    formality = Column(Float, nullable=True)           # 1-5
    price = Column(Float, nullable=True)
    source = Column(String, default="scraped")         # scraped | user
    source_url = Column(String, nullable=True)         # original product page
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    actions = relationship("SwipeAction", back_populates="item")


class SwipeAction(Base):
    """Records a user's swipe on an item — preference signal for AI training."""
    __tablename__ = "swipe_actions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    item_id = Column(String, ForeignKey("swipe_items.id"), nullable=False)
    action = Column(
        SAEnum("like", "dislike", "superlike", "save", name="swipe_action_enum"),
        nullable=False,
    )
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    item = relationship("SwipeItem", back_populates="actions")
