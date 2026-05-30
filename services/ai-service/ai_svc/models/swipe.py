"""Swipe minigame models — style preference collection."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Enum as SAEnum, Text
from sqlalchemy.orm import relationship
from ai_svc.database import Base


class SwipeItem(Base):
    __tablename__ = "swipe_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    image_url = Column(String, nullable=False)
    category = Column(String, nullable=True)
    subcategory = Column(String, nullable=True)
    brand = Column(String, nullable=True)
    style_tags = Column(Text, nullable=True)
    colors = Column(Text, nullable=True)
    pattern = Column(String, nullable=True)
    season = Column(String, nullable=True)
    formality = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    source = Column(String, default="scraped")
    source_url = Column(String, nullable=True)
    # "male" | "female" | "unisex" | None — for gender-filtered swipe decks.
    gender = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    actions = relationship("SwipeAction", back_populates="item")


class SwipeAction(Base):
    __tablename__ = "swipe_actions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # user_id is a cross-service reference — no FK constraint
    user_id = Column(String, nullable=False, index=True)
    # item_id references swipe_items in the SAME service — FK kept
    item_id = Column(String, ForeignKey("swipe_items.id"), nullable=False, index=True)
    action = Column(
        SAEnum("like", "dislike", "superlike", "save", name="swipe_action_enum"),
        nullable=False,
    )
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    item = relationship("SwipeItem", back_populates="actions")
