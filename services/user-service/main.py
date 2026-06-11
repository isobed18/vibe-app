import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from user_svc.config import CORS_ORIGINS
from user_svc.database import init_db
from user_svc.routers import auth, users, follows, notifications, internal, websocket, achievements, wardrobe
from user_svc.core.middleware import LoggingMiddleware, add_exception_handlers
from user_svc.core.metrics import setup_metrics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.user")


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    init_db()
    # Capture the running event loop so synchronous request handlers (which run
    # in worker threads) can push WebSocket notifications via the manager.
    websocket.register_loop(asyncio.get_running_loop())
    logger.info("✅ User Service ready")
    yield
    logger.info("🛑 User Service shutting down")


app = FastAPI(
    title="Vibe User Service",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS — restrict origins in production via CORS_ORIGINS env var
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
setup_metrics(app, "user-service")

add_exception_handlers(app)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(follows.router)
app.include_router(notifications.router)
app.include_router(internal.router)
app.include_router(websocket.router)
app.include_router(achievements.router)
app.include_router(wardrobe.router)


@app.get("/health", tags=["ops"])
def health():
    from user_svc.database import engine
    from sqlalchemy import text
    checks: dict = {}

    # DB check
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:
        checks["db"] = f"error: {exc}"

    overall = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "service": "user-service", **checks}
