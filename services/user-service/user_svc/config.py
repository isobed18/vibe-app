import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./user.db")
SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days
CONTENT_SERVICE_URL = os.getenv("CONTENT_SERVICE_URL", "http://content-service:8002")
LEAGUE_SERVICE_URL = os.getenv("LEAGUE_SERVICE_URL", "http://league-service:8003")
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
