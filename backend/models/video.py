import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.database import Base

class VideoSubmission(Base):
    __tablename__ = "video_submissions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    battle_id = Column(String, ForeignKey("battles.id", ondelete="CASCADE"), nullable=False)
    
    video_url = Column(String, nullable=False)
    thumbnail_url = Column(String, nullable=True)
    submitted_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="submissions")
    battle = relationship("Battle", back_populates="submissions")
