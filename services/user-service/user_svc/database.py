from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from user_svc.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_recycle=3600,
)

# Enable WAL mode for SQLite — better read/write concurrency
if DATABASE_URL.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _set_wal(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA journal_mode=WAL")
        dbapi_conn.execute("PRAGMA synchronous=NORMAL")
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _apply_migrations():
    """
    Lightweight SQLite column migrations for iterative development.
    Idempotent: adds columns only if they don't already exist.
    In a production environment, replace this with Alembic.
    """
    if not DATABASE_URL.startswith("sqlite"):
        return
    _MIGRATIONS = [
        ("users", "push_token", "VARCHAR(500)"),
        ("users", "current_streak", "INTEGER DEFAULT 0"),
        ("users", "longest_streak", "INTEGER DEFAULT 0"),
        ("users", "last_active_date", "DATE"),
        ("users", "posts_count", "INTEGER DEFAULT 0"),
        ("users", "battle_wins", "INTEGER DEFAULT 0"),
        ("users", "post_streak", "INTEGER DEFAULT 0"),
        ("users", "longest_post_streak", "INTEGER DEFAULT 0"),
        ("users", "last_post_date", "DATE"),
        ("users", "streak_week_key", "VARCHAR(8)"),
        ("users", "streak_week_mask", "VARCHAR(7) DEFAULT '-------'"),
        ("users", "streak_saves_used", "INTEGER DEFAULT 0"),
        ("users", "battle_streak", "INTEGER DEFAULT 0"),
        ("users", "longest_battle_streak", "INTEGER DEFAULT 0"),
        ("users", "last_battle_date", "DATE"),
        ("users", "weekly_battle_wins", "INTEGER DEFAULT 0"),
        ("users", "last_ranked_at", "TIMESTAMP"),
        ("users", "gender", "VARCHAR(10)"),
        ("users", "promo_active", "INTEGER DEFAULT 0"),
        ("users", "rank_shield", "INTEGER DEFAULT 0"),
        ("users", "ranked_declines", "INTEGER DEFAULT 0"),
        ("users", "last_decline_at", "TIMESTAMP"),
        ("wardrobe_items", "ai_status", "VARCHAR(20) DEFAULT 'completed'"),
        ("wardrobe_items", "s3_object_key", "VARCHAR(500)"),
        ("wardrobe_items", "processed_s3_object_key", "VARCHAR(500)"),
    ]
    with engine.connect() as conn:
        for table, column, col_type in _MIGRATIONS:
            try:
                conn.execute(
                    __import__("sqlalchemy").text(
                        f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"
                    )
                )
                conn.commit()
            except Exception:
                pass  # Column already exists


def init_db():
    from user_svc.models import user, follow, notification, achievement, wardrobe  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _apply_migrations()
