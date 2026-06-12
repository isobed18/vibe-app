import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from content_svc.config import CORS_ORIGINS, UPLOAD_DIR
from content_svc.database import init_db
from content_svc.routers import vibes, posts, ratings, likes, comments
from content_svc.core.middleware import LoggingMiddleware, add_exception_handlers
from content_svc.core.metrics import setup_metrics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.content")


def _seed_freestyle_vibe():
    """Permanent catch-all vibe for normal (non-ranked, vibe-less) posts.

    Post.vibe_id is a NOT NULL FK, so vibe-less posts reference this row.
    kind='custom' keeps it out of /vibes/current and listings.
    """
    from datetime import datetime, timezone
    from content_svc.database import SessionLocal
    from content_svc.models.vibe import Vibe

    db = SessionLocal()
    try:
        if not db.query(Vibe).filter(Vibe.id == "FREESTYLE").first():
            db.add(Vibe(
                id="FREESTYLE",
                week_number=0,
                prompt_text="Serbest paylaşım",
                emoji="📸",
                description="Vibe'sız normal post",
                kind="custom",
                start_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
                end_at=datetime(2100, 1, 1, tzinfo=timezone.utc),
            ))
            db.commit()
            logger.info("Seeded FREESTYLE vibe")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _seed_freestyle_vibe()
    logger.info("✅ Content Service ready")
    yield
    logger.info("🛑 Content Service shutting down")


app = FastAPI(
    title="Vibe Content Service",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

origins = CORS_ORIGINS if CORS_ORIGINS != ["*"] else ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(LoggingMiddleware)
setup_metrics(app, "content-service")

add_exception_handlers(app)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.include_router(vibes.router)
app.include_router(posts.router)
app.include_router(ratings.router)
app.include_router(likes.router)
app.include_router(comments.router)


@app.get("/health", tags=["ops"])
def health():
    import httpx as _httpx
    from content_svc.database import engine
    from content_svc.config import USER_SERVICE_URL, LEAGUE_SERVICE_URL
    from sqlalchemy import text
    checks: dict = {}

    # DB check
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:
        checks["db"] = f"error: {exc}"

    # Upstream reachability checks (use /ready or simple ping to avoid circular chains)
    for name, url in [("user_service", USER_SERVICE_URL), ("league_service", LEAGUE_SERVICE_URL)]:
        try:
            # Use /docs (always fast, no upstream deps) instead of /health to avoid circular chain
            r = _httpx.get(f"{url}/docs", timeout=1.5, follow_redirects=False)
            checks[name] = "ok" if r.status_code in (200, 307) else f"http_{r.status_code}"
        except Exception:
            checks[name] = "unreachable"

    overall = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "service": "content-service", **checks}
