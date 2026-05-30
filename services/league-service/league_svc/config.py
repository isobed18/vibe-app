import os
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./league.db")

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
CONTENT_SERVICE_URL = os.getenv("CONTENT_SERVICE_URL", "http://content-service:8002")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
POINTS = {
    "base_per_star": 20,
    "bonus_10_raters": 10,
    "bonus_25_raters_public": 15,
    "matchup_winner": 25,
    "late_penalty": -5,
    "late_hours_threshold": 6,
}

# ── Battle modes ──────────────────────────────────────────────────────────────
# A battle without a weekly vibe ("freestyle") can still be queued, but the
# weekly vibe is the headline competition: it grants more RP, bonus XP, and a
# special badge. Freestyle grants reduced RP so the ladder rewards showing up
# for the weekly theme.
FREESTYLE_VIBE = "FREESTYLE"
WEEKLY_VIBE_RP_MULT = 1.5       # weekly-vibe wins/losses scaled up
WEEKLY_VIBE_XP_BONUS = 25       # extra XP for a weekly-vibe win
FREESTYLE_RP_MULT = 0.6         # freestyle RP is muted

# ── Inactivity rank decay ─────────────────────────────────────────────────────
# Climbing is meant to be earned and maintained. After a grace period of no
# ranked activity, rank points decay slowly. Penalties are intentionally small
# and capped so a returning player isn't punished harshly.
RANK_DECAY_GRACE_DAYS = 10
RANK_DECAY_PER_DAY = 3
RANK_DECAY_CAP = 150
# RP floor below which decay never pushes you (protects new/low players).
RANK_DECAY_FLOOR = 400
