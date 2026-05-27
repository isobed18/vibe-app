import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from ai_svc.config import CORS_ORIGINS
from ai_svc.database import init_db, SessionLocal
from ai_svc.routers import swipe, ai, vibe_check
from ai_svc.core.middleware import LoggingMiddleware, add_exception_handlers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.ai")


SEED_ITEMS = [
    ("Oversized Blazer",        "outerwear", "zara",   ["smart-casual", "office"],     ["black", "white"],   129.90),
    ("Slim Fit Jeans",          "bottoms",   "zara",   ["casual", "everyday"],          ["indigo", "black"],   49.90),
    ("Cropped Hoodie",          "tops",      "hm",     ["streetwear", "casual"],        ["grey", "cream"],     34.99),
    ("Leather Ankle Boots",     "shoes",     "zara",   ["edgy", "rock"],                ["black"],            159.00),
    ("Wide Leg Trousers",       "bottoms",   "hm",     ["minimalist", "chic"],          ["navy", "beige"],     44.99),
    ("Floral Midi Dress",       "dresses",   "zara",   ["feminine", "boho"],            ["floral", "pink"],    79.90),
    ("Denim Jacket",            "outerwear", "levis",  ["casual", "streetwear"],        ["blue"],              89.99),
    ("White Sneakers",          "shoes",     "nike",   ["sporty", "everyday"],          ["white"],             95.00),
    ("Ribbed Turtleneck",       "tops",      "hm",     ["minimalist", "classic"],       ["cream", "black"],    29.99),
    ("Pleated Mini Skirt",      "bottoms",   "zara",   ["girly", "y2k"],                ["beige", "plaid"],    39.90),
    ("Trench Coat",             "outerwear", "mango",  ["classic", "smart-casual"],     ["camel"],            149.99),
    ("Chunky Loafers",          "shoes",     "zara",   ["preppy", "smart-casual"],      ["black", "tan"],      99.90),
    ("Cargo Pants",             "bottoms",   "hm",     ["streetwear", "utility"],       ["green", "khaki"],    49.99),
    ("Satin Slip Dress",        "dresses",   "zara",   ["elegant", "date-night"],       ["gold", "silver"],    69.90),
    ("Knit Cardigan",           "tops",      "uniqlo", ["cozy", "minimalist"],          ["oatmeal", "grey"],   59.90),
    ("Platform Boots",          "shoes",     "dr-martens", ["grunge", "edgy"],          ["black"],            179.00),
    ("Linen Wide-Leg Pants",    "bottoms",   "arket",  ["minimalist", "summer"],        ["white", "sand"],     79.00),
    ("Bucket Hat",              "accessories","hm",    ["streetwear", "y2k"],           ["black", "beige"],    19.99),
    ("Oversized Graphic Tee",   "tops",      "hm",     ["streetwear", "casual"],        ["white", "black"],    24.99),
    ("Tailored Blazer",         "outerwear", "mango",  ["office", "smart-casual"],      ["grey", "black"],    119.99),
]


def _seed_swipe_items(db: Session) -> None:
    from ai_svc.models.swipe import SwipeItem
    count = db.query(SwipeItem).count()
    if count >= len(SEED_ITEMS):
        return
    logger.info("Seeding %d swipe items…", len(SEED_ITEMS))
    for name, cat, brand, tags, colors, price in SEED_ITEMS:
        existing = db.query(SwipeItem).filter(SwipeItem.name == name).first()
        if existing:
            continue
        item = SwipeItem(
            id=str(uuid.uuid4()),
            name=name,
            image_url=f"https://picsum.photos/seed/{uuid.uuid4().hex[:8]}/400/600",
            category=cat,
            brand=brand,
            style_tags=json.dumps(tags),
            colors=json.dumps(colors),
            price=price,
            source="seed",
        )
        db.add(item)
    db.commit()
    logger.info("✅ Swipe items seeded")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db: Session = SessionLocal()
    try:
        _seed_swipe_items(db)
    finally:
        db.close()
    logger.info("✅ AI Service ready")
    yield
    logger.info("🛑 AI Service shutting down")


app = FastAPI(
    title="Vibe AI Service",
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

app.include_router(swipe.router)
app.include_router(ai.router)
app.include_router(vibe_check.router)


@app.get("/health", tags=["ops"])
def health():
    from ai_svc.database import engine
    from sqlalchemy import text
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "service": "ai-service", "db": db_status}
