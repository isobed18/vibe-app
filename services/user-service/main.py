from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from user_svc.config import CORS_ORIGINS
from user_svc.database import init_db
from user_svc.routers import auth, users, follows, notifications, internal, websocket


@asynccontextmanager
async def lifespan(app):
    init_db()
    print("✅ User Service ready")
    yield


app = FastAPI(title="Vibe User Service", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(follows.router)
app.include_router(notifications.router)
app.include_router(internal.router)
app.include_router(websocket.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "user-service"}
