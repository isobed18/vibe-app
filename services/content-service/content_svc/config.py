import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./content.db")

APP_ENV = os.getenv("APP_ENV", "development").lower()
SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars")
if APP_ENV == "production" and SECRET_KEY.startswith("vibe-dev-secret"):
    raise RuntimeError(
        "Insecure SECRET_KEY in production. Set a strong value: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8001")
LEAGUE_SERVICE_URL = os.getenv("LEAGUE_SERVICE_URL", "http://league-service:8003")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
UPLOAD_DIR.mkdir(exist_ok=True)
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
MAX_VIDEO_SIZE_MB = 100
POINTS = {
    "base_per_star": 20,
    "bonus_10_raters": 10,
    "bonus_25_raters_public": 15,
    "matchup_winner": 25,
    "late_penalty": -5,
    "late_hours_threshold": 6,
}
