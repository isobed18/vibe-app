from sqlalchemy import Column, String, Integer, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from vibe_api.database import Base


class PointsLedger(Base):
    __tablename__ = "points_ledger"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    delta = Column(Integer, nullable=False)          # positive or negative
    reason = Column(String(100), nullable=False)     # 'post_rating', 'matchup_win', 'bonus_raters', etc.
    ref_id = Column(String, nullable=True)           # post_id or matchup_id for traceability
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="points_ledger")
