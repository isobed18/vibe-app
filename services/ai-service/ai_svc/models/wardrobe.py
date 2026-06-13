"""Wardrobe item models — per-user clothing inventory with embeddings."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Float, DateTime, Integer, Text, LargeBinary
from ai_svc.database import Base


class WardrobeItem(Base):
    __tablename__ = "wardrobe_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False, index=True)
    label = Column(String(50), nullable=False)          # top, pants, shoes, bag, etc.
    name = Column(String(200), nullable=True)            # user-given name or auto-detected
    image_url = Column(String(500), nullable=False)      # stored image path
    thumbnail_url = Column(String(500), nullable=True)
    embedding_blob = Column(LargeBinary, nullable=True)  # 768d float32 = 3072 bytes
    embedding_dim = Column(Integer, default=768)
    dominant_colors = Column(Text, nullable=True)        # JSON list
    style_tags = Column(Text, nullable=True)             # JSON list of detected styles
    pixel_ratio = Column(Float, nullable=True)           # relative size in source image
    source = Column(String(50), default="upload")        # upload, segmented, manual
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class OutfitReaction(Base):
    """Stores user save/reject reactions on AI outfit suggestions."""
    __tablename__ = "outfit_reactions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False, index=True)
    outfit_hash = Column(String(64), nullable=False)     # sha256 of sorted item IDs
    item_ids = Column(Text, nullable=False)              # JSON list of item IDs
    reaction = Column(String(10), nullable=False)        # "saved" or "rejected"
    style = Column(String(50), nullable=True)            # detected style group
    combined_score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class SavedOutfit(Base):
    """A user-composed outfit (their own combination), with a compatibility score.

    An outfit can mix the user's own wardrobe items (`item_ids`) with catalog
    pieces from Polyvore recommendations (`catalog_items`) — saving no longer
    requires importing catalog pieces into the wardrobe first.
    """
    __tablename__ = "saved_outfits"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False, index=True)
    name = Column(String(120), nullable=True)
    item_ids = Column(Text, nullable=False)               # JSON list of wardrobe item IDs
    catalog_items = Column(Text, nullable=True)           # JSON list of {item_id, image_url, category, name}
    score = Column(Float, nullable=True)                  # OT compatibility score [0,1]
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class TryOnUsage(Base):
    """Tracks user daily TryOn usage limits."""
    __tablename__ = "tryon_usages"

    user_id = Column(String, primary_key=True)
    usage_date = Column(String(10), primary_key=True)  # YYYY-MM-DD format
    count = Column(Integer, default=0, nullable=False)
