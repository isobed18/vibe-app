from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.sql import func
import uuid
from content_svc.database import Base


class Comment(Base):
    __tablename__ = "comments"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # user_id is cross-service — no FK constraint
    user_id = Column(String, nullable=False, index=True)
    post_id = Column(String, ForeignKey("posts.id"), nullable=False, index=True)
    text = Column(String(500), nullable=False)
    is_active = Column(String, default="1", nullable=False)  # soft delete flag
    created_at = Column(DateTime(timezone=True), server_default=func.now())
