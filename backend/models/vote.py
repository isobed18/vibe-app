import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.database import Base

class Vote(Base):
    __tablename__ = "votes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    battle_id = Column(String, ForeignKey("battles.id", ondelete="CASCADE"), nullable=False, index=True)
    voter_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    voted_for_user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('battle_id', 'voter_id', name='uq_battle_voter'),
    )

    # Relationships
    battle = relationship("Battle", back_populates="votes")
    voter = relationship("User", back_populates="votes")
    # voted_for_user relates to User but doesn't need strict back_populates
