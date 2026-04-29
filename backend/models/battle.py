import uuid
from datetime import datetime, timedelta
from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.database import Base

class VibePrompt(Base):
    __tablename__ = "vibe_prompts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    prompt_text = Column(String, nullable=False)
    league_id = Column(String, ForeignKey("leagues.id", ondelete="CASCADE"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    battles = relationship("Battle", back_populates="prompt")

class Battle(Base):
    __tablename__ = "battles"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    league_id = Column(String, ForeignKey("leagues.id", ondelete="CASCADE"), nullable=False)
    user1_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    user2_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    vibe_prompt_id = Column(String, ForeignKey("vibe_prompts.id", ondelete="RESTRICT"), nullable=False)
    
    # pending (waiting for video), active (voting), completed (resolved)
    status = Column(String(20), default="pending", index=True) 
    
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, default=lambda: datetime.utcnow() + timedelta(days=2))

    # Relationships
    league = relationship("League", back_populates="battles")
    prompt = relationship("VibePrompt", back_populates="battles")
    
    # Separate explicit relationships for users instead of back_populates to avoid conflicts
    user1 = relationship("User", foreign_keys=[user1_id])
    user2 = relationship("User", foreign_keys=[user2_id])
    
    submissions = relationship("VideoSubmission", back_populates="battle", cascade="all, delete-orphan")
    votes = relationship("Vote", back_populates="battle", cascade="all, delete-orphan")
