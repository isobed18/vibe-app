import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./user.db")

# ── Security: refuse to boot with an insecure secret in production ────────────
APP_ENV = os.getenv("APP_ENV", "development").lower()
SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars")
if APP_ENV == "production" and SECRET_KEY.startswith("vibe-dev-secret"):
    raise RuntimeError(
        "Insecure SECRET_KEY in production. Set a strong value: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days
CONTENT_SERVICE_URL = os.getenv("CONTENT_SERVICE_URL", "http://content-service:8002")
LEAGUE_SERVICE_URL = os.getenv("LEAGUE_SERVICE_URL", "http://league-service:8003")
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
