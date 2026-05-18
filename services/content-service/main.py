from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from content_svc.config import UPLOAD_DIR
from content_svc.database import init_db
from content_svc.routers import vibes, posts, ratings


@asynccontextmanager
async def lifespan(app):
    init_db()
    print("✅ Content Service ready")
    yield


app = FastAPI(title="Vibe Content Service", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.include_router(vibes.router)
app.include_router(posts.router)
app.include_router(ratings.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "content-service"}
