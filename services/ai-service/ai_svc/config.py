import os
from pathlib import Path

# Project root — configurable via env (Docker sets PROJECT_ROOT=/workspace or similar)
# Local: services/ai-service/ai_svc/config.py → 3 levels up = WardrobeAware/
# Docker: /app/ai_svc/config.py → parents[3] would fail; use env var
def _resolve_project_root() -> Path:
    env_val = os.getenv("PROJECT_ROOT")
    if env_val:
        return Path(env_val)
    this = Path(__file__).resolve()
    # Try going up until we find a known landmark (models/ dir)
    for p in this.parents:
        if (p / "models").exists() or (p / "pipeline").exists():
            return p
    # Fallback: 2 levels up from this file (/app/ai_svc → /app)
    return this.parent.parent

PROJECT_ROOT = _resolve_project_root()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ai.db")

APP_ENV = os.getenv("APP_ENV", "development").lower()
SECRET_KEY = os.getenv("SECRET_KEY", "vibe-dev-secret-change-in-production-32chars")
if APP_ENV == "production" and SECRET_KEY.startswith("vibe-dev-secret"):
    raise RuntimeError(
        "Insecure SECRET_KEY in production. Set a strong value: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7
CONTENT_SERVICE_URL = os.getenv("CONTENT_SERVICE_URL", "http://content-service:8002")
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8001")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
