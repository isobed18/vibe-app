from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from content_svc.database import Base


class Rating(Base):
    __tablename__ = "ratings"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # rater_id is a plain String column — no FK constraint (cross-service)
    rater_id = Column(String, nullable=False)
    post_id = Column(String, ForeignKey("posts.id"), nullable=False, index=True)
    score = Column(Integer, nullable=False)  # 1-5
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("rater_id", "post_id", name="uq_rater_post"),)

    post = relationship("Post", back_populates="ratings")
