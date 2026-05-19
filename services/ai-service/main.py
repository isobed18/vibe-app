from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from ai_svc.database import init_db
from ai_svc.routers import swipe, ai


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    print("✅ AI Service ready")
    yield
    print("🛑 AI Service shutting down")


app = FastAPI(title="Vibe AI Service", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(swipe.router)
app.include_router(ai.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-service"}
