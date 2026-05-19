"""
Cross-service HTTP helpers for league-service.

All calls are synchronous (httpx) since we're inside regular FastAPI endpoints,
not async background tasks. Failures are handled gracefully — never crash the
caller if user-service is temporarily unavailable.
"""

import logging
from typing import Dict, List, Optional
import httpx

from league_svc.config import USER_SERVICE_URL

logger = logging.getLogger("league_svc.services")

# ── Username hydration ────────────────────────────────────────────────────────

def fetch_usernames(user_ids: List[str]) -> Dict[str, Dict]:
    """
    Batch fetch user profile data from user-service.
    GET /internal/users?ids=id1,id2,...
    Returns: {user_id: {id, username, avatar_url, rank_tier}}
    Falls back to {user_id: {id, username: user_id, ...}} on failure.
    """
    if not user_ids:
        return {}

    fallback = {uid: {"id": uid, "username": uid, "avatar_url": None, "rank_tier": None} for uid in user_ids}

    try:
        ids_param = ",".join(user_ids)
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users",
            params={"ids": ids_param},
            timeout=5.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            # Fill in any missing users with fallback
            for uid in user_ids:
                if uid not in data:
                    data[uid] = fallback[uid]
            return data
    except Exception as e:
        logger.warning(f"fetch_usernames failed: {e}")

    return fallback


def get_username(user_id: str) -> str:
    """Convenience wrapper — returns just the username string."""
    result = fetch_usernames([user_id])
    return result.get(user_id, {}).get("username", user_id)


# ── XP / RP award ─────────────────────────────────────────────────────────────

def award_user(user_id: str, xp: int, rp: int, reason: str) -> bool:
    """
    Award XP and/or rank points to a user via user-service.
    POST /internal/users/{user_id}/award
    Body: {xp, rp, reason}
    Returns True on success, False on failure.
    """
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/award",
            json={"xp": xp, "rp": rp, "reason": reason},
            timeout=5.0,
        )
        if resp.status_code == 200:
            logger.info(f"Awarded user {user_id}: xp={xp} rp={rp} reason={reason}")
            return True
        else:
            logger.warning(f"award_user non-200 for {user_id}: {resp.status_code} {resp.text}")
    except Exception as e:
        logger.warning(f"award_user failed for {user_id}: {e}")
    return False
