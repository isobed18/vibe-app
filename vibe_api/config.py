import os
from pathlib import Path

BASE_DIR = Path(__file__).parent

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./vibe.db")

SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days

UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_VIDEO_SIZE_MB = 100
MAX_VIDEO_DURATION_SECONDS = 60

POINTS = {
    "base_per_star": 20,        # avg_rating * 20
    "bonus_10_raters": 10,
    "bonus_25_raters_public": 15,
    "matchup_winner": 25,
    "late_penalty": -5,
    "late_hours_threshold": 6,
}

CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
