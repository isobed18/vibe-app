from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from user_svc.config import DATABASE_URL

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
    from user_svc.models import user, follow, notification  # noqa: F401
    Base.metadata.create_all(bind=engine)
