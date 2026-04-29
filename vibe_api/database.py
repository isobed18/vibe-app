from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from vibe_api.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from vibe_api.models import user, league, vibe, post, rating, points, swipe  # noqa: F401
    Base.metadata.create_all(bind=engine)
