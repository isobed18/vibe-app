import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from content_svc.config import CORS_ORIGINS, UPLOAD_DIR
from content_svc.database import init_db
from content_svc.routers import vibes, posts, ratings, likes, comments
from content_svc.core.middleware import LoggingMiddleware, add_exception_handlers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.content")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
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

add_exception_handlers(app)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.include_router(vibes.router)
app.include_router(posts.router)
app.include_router(ratings.router)
app.include_router(likes.router)
app.include_router(comments.router)


@app.get("/health", tags=["ops"])
def health():
    from content_svc.database import engine
    from sqlalchemy import text
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "service": "content-service", "db": db_status}
