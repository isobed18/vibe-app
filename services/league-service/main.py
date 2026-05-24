import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from league_svc.config import CORS_ORIGINS
from league_svc.database import init_db
from league_svc.routers import leagues, seasons, battles, websocket, internal
from league_svc.core.middleware import LoggingMiddleware, add_exception_handlers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.league")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("✅ League Service ready")
    yield
    logger.info("🛑 League Service shutting down")


app = FastAPI(
    title="Vibe League Service",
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

app.include_router(leagues.router)
app.include_router(seasons.router)
app.include_router(battles.router)
app.include_router(websocket.router)
app.include_router(internal.router)


@app.get("/health", tags=["ops"])
def health():
    from league_svc.database import engine
    from sqlalchemy import text
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "service": "league-service", "db": db_status}
