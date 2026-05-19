from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from vibe_api.config import CORS_ORIGINS, UPLOAD_DIR
from vibe_api.database import init_db
from vibe_api.routers import auth, leagues, vibes, posts, ratings, swipe, ai
from vibe_api.routers import follows, battles, seasons, notifications, websocket


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    print("✅ Vibe API ready")
    yield
    print("🛑 Vibe API shutting down")


app = FastAPI(title="Vibe API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS if CORS_ORIGINS != ["*"] else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

app.include_router(auth.router)
app.include_router(leagues.router)
app.include_router(vibes.router)
app.include_router(posts.router)
app.include_router(ratings.router)
app.include_router(swipe.router)
app.include_router(ai.router)
# New social & battle features
app.include_router(follows.router)
app.include_router(battles.router)
app.include_router(seasons.router)
app.include_router(notifications.router)
app.include_router(websocket.router)


@app.get("/")
def health():
    return {"status": "ok", "app": "Vibe API v1.0"}
