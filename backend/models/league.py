import uuid
from datetime import datetime
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, Table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.database import Base

class LeagueMember(Base):
    __tablename__ = "league_members"
    
    league_id = Column(String, ForeignKey("leagues.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role = Column(String(20), default="member") # host, member
    joined_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="leagues")
    league = relationship("League", back_populates="members")

class League(Base):
    __tablename__ = "leagues"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(100), nullable=False)
    description = Column(String, nullable=True)
    is_public = Column(Boolean, default=True)
    invite_code = Column(String(10), unique=True, nullable=True, index=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    members = relationship("LeagueMember", back_populates="league", cascade="all, delete-orphan")
    battles = relationship("Battle", back_populates="league", cascade="all, delete-orphan")
