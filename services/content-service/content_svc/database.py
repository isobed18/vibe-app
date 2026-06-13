from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from content_svc.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_recycle=3600,
)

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
    """Idempotent SQLite column adds for iterative dev."""
    if not DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text
    migrations = [
        ("vibes", "kind", "VARCHAR(10) DEFAULT 'weekly'"),
        ("posts", "is_ranked", "INTEGER DEFAULT 0"),
    ]
    with engine.connect() as conn:
        for table, col, col_type in migrations:
            try:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                conn.commit()
            except Exception:
                pass  # already exists
        try:
            columns = conn.execute(text("PRAGMA table_info(posts)")).mappings().all()
            vibe_col = next((c for c in columns if c.get("name") == "vibe_id"), None)
            if vibe_col and int(vibe_col.get("notnull") or 0) == 1:
                conn.execute(text("PRAGMA foreign_keys=OFF"))
                conn.execute(text("""
                    CREATE TABLE posts_new (
                        id VARCHAR PRIMARY KEY,
                        user_id VARCHAR NOT NULL,
                        league_id VARCHAR,
                        vibe_id VARCHAR,
                        video_url VARCHAR(500) NOT NULL,
                        thumbnail_url VARCHAR(500),
                        caption VARCHAR(300),
                        visibility VARCHAR(12) NOT NULL,
                        is_ranked BOOLEAN DEFAULT 0 NOT NULL,
                        avg_rating FLOAT NOT NULL,
                        rating_count FLOAT NOT NULL,
                        vibe_match_score FLOAT,
                        is_active BOOLEAN NOT NULL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """))
                conn.execute(text("""
                    INSERT INTO posts_new (
                        id, user_id, league_id, vibe_id, video_url, thumbnail_url,
                        caption, visibility, is_ranked, avg_rating, rating_count,
                        vibe_match_score, is_active, created_at
                    )
                    SELECT
                        id, user_id, league_id, vibe_id, video_url, thumbnail_url,
                        caption, visibility, is_ranked, avg_rating, rating_count,
                        vibe_match_score, is_active, created_at
                    FROM posts
                """))
                conn.execute(text("DROP TABLE posts"))
                conn.execute(text("ALTER TABLE posts_new RENAME TO posts"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_posts_feed ON posts (visibility, is_active, created_at)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_posts_user_id ON posts (user_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_posts_league_id ON posts (league_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_posts_vibe_id ON posts (vibe_id)"))
                conn.execute(text("PRAGMA foreign_keys=ON"))
                conn.commit()
        except Exception:
            pass


def init_db():
    from content_svc.models import post, rating, vibe, like, comment  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _apply_migrations()
