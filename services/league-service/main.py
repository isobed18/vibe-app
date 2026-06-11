import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from league_svc.config import CORS_ORIGINS
from league_svc.database import init_db, SessionLocal
from league_svc.routers import leagues, seasons, battles, websocket, internal
from league_svc.core.middleware import LoggingMiddleware, add_exception_handlers
from league_svc.core.metrics import setup_metrics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.league")


async def _expire_ranked_queue():
    """Background task: expire waiting queue entries older than 30 minutes."""
    from league_svc.models.league import RankedQueueEntry, QueueStatus
    while True:
        try:
            await asyncio.sleep(300)  # run every 5 minutes
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
            db = SessionLocal()
            try:
                expired = (
                    db.query(RankedQueueEntry)
                    .filter(
                        RankedQueueEntry.status == QueueStatus.waiting,
                        RankedQueueEntry.joined_at < cutoff,
                    )
                    .all()
                )
                for entry in expired:
                    entry.status = QueueStatus.expired
                if expired:
                    db.commit()
                    logger.info("Expired %d stale ranked queue entries", len(expired))
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("_expire_ranked_queue error: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(_expire_ranked_queue())
    logger.info("✅ League Service ready")
    yield
    task.cancel()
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
setup_metrics(app, "league-service")

add_exception_handlers(app)

app.include_router(leagues.router)
app.include_router(seasons.router)
app.include_router(battles.router)
app.include_router(websocket.router)
app.include_router(internal.router)


@app.get("/health", tags=["ops"])
def health():
    import httpx as _httpx
    from league_svc.database import engine
    from league_svc.config import USER_SERVICE_URL, CONTENT_SERVICE_URL
    from sqlalchemy import text
    checks: dict = {}

    # DB check
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:
        checks["db"] = f"error: {exc}"

    # Upstream reachability checks (use /docs to avoid circular health-check chains)
    for name, url in [("user_service", USER_SERVICE_URL), ("content_service", CONTENT_SERVICE_URL)]:
        try:
            r = _httpx.get(f"{url}/docs", timeout=1.5, follow_redirects=False)
            checks[name] = "ok" if r.status_code in (200, 307) else f"http_{r.status_code}"
        except Exception:
            checks[name] = "unreachable"

    overall = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "service": "league-service", **checks}
