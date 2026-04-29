import os
from pathlib import Path

# Centralized Configuration
# Change this IP to your machine's LAN IP
HOST_IP = "192.168.1.7" 
PORT = "8000"
BASE_URL = f"http://{HOST_IP}:{PORT}"

# Data Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_ROOT = BASE_DIR / "data" / "polyvore_outfits"

METADATA_PATH = DATA_ROOT / "polyvore_item_metadata.json"
IMAGES_DIR = DATA_ROOT / "images"

# Environment / Service Credentials
POSTGRES_USER = os.getenv("POSTGRES_USER", "vibe")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "vibe")
POSTGRES_DB = os.getenv("POSTGRES_DB", "vibe")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DATABASE_URL = f"postgresql+asyncpg://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
# Synchronous URL for migrations
SYNC_DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
