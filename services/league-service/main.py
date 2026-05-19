from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from league_svc.database import init_db
from league_svc.routers import leagues, seasons, battles, websocket


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    print("✅ League Service ready")
    yield
    print("🛑 League Service shutting down")


app = FastAPI(title="Vibe League Service", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(leagues.router)
app.include_router(seasons.router)
app.include_router(battles.router)
app.include_router(websocket.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "league-service"}
