import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from ai_svc.config import CORS_ORIGINS
from ai_svc.database import init_db, SessionLocal
from ai_svc.routers import swipe, ai, vibe_check, wardrobe
from ai_svc.core.middleware import LoggingMiddleware, add_exception_handlers
from ai_svc.core.metrics import setup_metrics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vibe.ai")

RAW_STYLE_DIR = Path(os.environ.get("RAW_STYLE_DIR", "/data/raw"))
STYLE_DATASET_SOURCE = "style_dataset"
STYLE_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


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


def _seed_style_dataset_items(db: Session) -> None:
    from ai_svc.models.swipe import SwipeItem

    if not RAW_STYLE_DIR.exists():
        logger.info("Raw style dataset not mounted at %s; using demo swipe items only", RAW_STYLE_DIR)
        return

    existing = db.query(SwipeItem).filter(SwipeItem.source == STYLE_DATASET_SOURCE).count()
    if existing > 0:
        logger.info("Style dataset swipe items already seeded: %d", existing)
        return

    max_total = int(os.environ.get("SWIPE_STYLE_MAX_TOTAL", "3000"))
    max_per_vibe = int(os.environ.get("SWIPE_STYLE_MAX_PER_VIBE", "50"))
    created = 0

    for vibe_dir in sorted(path for path in RAW_STYLE_DIR.iterdir() if path.is_dir()):
        vibe = vibe_dir.name
        image_paths = [
            path
            for path in sorted(vibe_dir.iterdir())
            if path.is_file() and path.suffix.lower() in STYLE_IMAGE_EXTENSIONS
        ][:max_per_vibe]

        for image_path in image_paths:
            rel_path = image_path.relative_to(RAW_STYLE_DIR).as_posix()
            item = SwipeItem(
                id=f"style:{vibe}:{image_path.stem}",
                name=vibe.replace("_", " ").title(),
                image_url=f"/ai/style-images/{rel_path}",
                category="style",
                brand=None,
                style_tags=json.dumps([vibe]),
                colors=None,
                price=None,
                source=STYLE_DATASET_SOURCE,
                source_url=str(image_path),
            )
            db.merge(item)
            created += 1
            if created >= max_total:
                db.commit()
                logger.info("Seeded %d style dataset swipe items from %s", created, RAW_STYLE_DIR)
                return

    db.commit()
    logger.info("Seeded %d style dataset swipe items from %s", created, RAW_STYLE_DIR)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db: Session = SessionLocal()
    try:
        _seed_style_dataset_items(db)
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
setup_metrics(app, "ai-service")

add_exception_handlers(app)

if RAW_STYLE_DIR.exists():
    app.mount("/ai/style-images", StaticFiles(directory=str(RAW_STYLE_DIR)), name="style-images")

# Mount wardrobe uploads directory for serving item images
WARDROBE_UPLOADS_DIR = Path("data/wardrobe_uploads")
WARDROBE_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/ai/wardrobe-uploads", StaticFiles(directory=str(WARDROBE_UPLOADS_DIR)), name="wardrobe-uploads")

# Polyvore swipe images (gender-tagged deck).
POLYVORE_SWIPE_DIR = Path("data/polyvore_swipe")
POLYVORE_SWIPE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/ai/polyvore-images", StaticFiles(directory=str(POLYVORE_SWIPE_DIR)), name="polyvore-images")

app.include_router(swipe.router)
app.include_router(ai.router)
app.include_router(vibe_check.router)
app.include_router(wardrobe.router)


@app.get("/health", tags=["ops"])
def health():
    from ai_svc.database import engine
    from sqlalchemy import text
    from ai_svc.core.http_client import circuit_states
    from ai_svc.core.cache import cache_status
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {
        "status": "ok",
        "service": "ai-service",
        "instance": os.environ.get("HOSTNAME", "local"),
        "db": db_status,
        "cache": cache_status(),
        "circuits": circuit_states(),
    }
