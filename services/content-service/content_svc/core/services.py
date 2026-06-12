"""
Inter-service HTTP helpers for content-service.
All calls are best-effort — failures are logged, never crash the caller.
"""
from __future__ import annotations

import logging
import uuid
from typing import Dict, List, Optional

import httpx

from content_svc.config import LEAGUE_SERVICE_URL, USER_SERVICE_URL

logger = logging.getLogger("vibe.content")

_TIMEOUT = httpx.Timeout(3.0, connect=2.0)


def _request_headers() -> dict[str, str]:
    return {"X-Request-ID": str(uuid.uuid4())}


def fetch_user_profiles(user_ids: List[str]) -> Dict[str, Dict]:
    """
    Batch-fetch {id, username, avatar_url, rank_tier} from user-service.
    Returns empty dict on any failure so callers can fall back gracefully.
    """
    if not user_ids:
        return {}
    ids_param = ",".join(user_ids)
    try:
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users",
            params={"ids": ids_param},
            headers=_request_headers(),
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        logger.warning("fetch_user_profiles failed: %s", exc)
    return {}


def fetch_followed_ids(user_id: str) -> List[str]:
    """
    Fetch the list of user_ids that *user_id* is following.
    Returns empty list on failure.
    """
    try:
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/following-ids",
            headers=_request_headers(),
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            data = resp.json()
            return [uid for uid in data.get("user_ids", []) if uid]
    except Exception as exc:
        logger.warning("fetch_followed_ids failed for %s: %s", user_id, exc)
    return []


def fetch_follow_statuses(user_id: str, target_user_ids: List[str]) -> Dict[str, bool]:
    """
    Batch-fetch whether user_id follows each target user.
    Returns false-y values on failure so the caller can still render posts.
    """
    ids = sorted({uid for uid in target_user_ids if uid and uid != user_id})
    if not ids:
        return {}
    try:
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/follow-status",
            params={"ids": ",".join(ids)},
            headers=_request_headers(),
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            data = resp.json()
            return {uid: bool(data.get(uid)) for uid in ids}
    except Exception as exc:
        logger.warning("fetch_follow_statuses failed for %s: %s", user_id, exc)
    return {}


def award_xp(user_id: str, xp: int, reason: str) -> bool:
    """
    Fire-and-forget XP award to user-service.
    Returns True on success, False on failure (caller should not care).
    """
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/award",
            json={"xp": xp, "rp": 0, "reason": reason},
            timeout=_TIMEOUT,
        )
        return resp.status_code == 200
    except Exception as exc:
        logger.warning("award_xp failed for %s: %s", user_id, exc)
    return False


def register_post_streak(user_id: str) -> dict:
    """
    Tell user-service a user shared an outfit today, advancing their daily
    post streak. Fire-and-forget — never blocks/blocks post creation.
    """
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/register-post",
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        logger.warning("register_post_streak failed for %s: %s", user_id, exc)
    return {}


def notify_user(
    user_id: str,
    type: str,
    title: str,
    body: str | None = None,
    related_id: str | None = None,
    send_push: bool = True,
) -> bool:
    """Fire-and-forget in-app notification + optional push via user-service."""
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/notify",
            json={
                "type": type,
                "title": title,
                "body": body,
                "related_id": related_id,
                "send_push": send_push,
            },
            timeout=_TIMEOUT,
        )
        return resp.status_code == 200
    except Exception as exc:
        logger.warning("notify_user failed for %s: %s", user_id, exc)
    return False


def notify_post_interaction(
    actor_id: str,
    owner_id: str,
    post_id: str,
    kind: str,
    extra: str | None = None,
) -> None:
    """
    Notify a post's owner that someone interacted with their outfit. Runs in a
    background task so it never adds latency to the like/comment/rate request.
    No self-notifications. `kind` ∈ {"like", "comment", "rating"}.
    """
    if not owner_id or actor_id == owner_id:
        return
    profiles = fetch_user_profiles([actor_id])
    uname = (profiles.get(actor_id, {}) or {}).get("username") or "Biri"
    templates = {
        "like": (f"@{uname} kombinini beğendi ❤️", None),
        "comment": (f"@{uname} kombinine yorum yaptı 💬", extra),
        "rating": (f"@{uname} kombinini puanladı ⭐", None),
    }
    title, body = templates.get(kind, (f"@{uname} kombininle etkileşime geçti", None))
    notify_user(
        owner_id,
        type=f"post_{kind}",
        title=title,
        body=body,
        related_id=post_id,
    )


def enter_ranked_queue(user_id: str, vibe_id: Optional[str], post_id: str) -> dict:
    """
    Auto-enter the ranked queue after post creation.
    Called for every public post — league-service handles deduplication.
    Fire-and-forget: never block post creation.
    """
    try:
        resp = httpx.post(
            f"{LEAGUE_SERVICE_URL}/internal/ranked/enter",
            json={"user_id": user_id, "vibe_id": vibe_id, "post_id": post_id},
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            result = resp.json()
            logger.info(
                "enter_ranked_queue %s vibe=%s: %s",
                user_id, vibe_id, result.get("status"),
            )
            return result
        logger.warning(
            "enter_ranked_queue non-200 for %s: %s %s",
            user_id, resp.status_code, resp.text[:200],
        )
    except Exception as exc:
        logger.warning("enter_ranked_queue failed for %s: %s", user_id, exc)
    return {}


def attach_post_to_matchup(league_id: str, vibe_id: str, user_id: str, post_id: str) -> bool:
    """
    Best-effort battle linkage after post creation.
    Returns True on success; callers must not roll back post creation on failure.
    """
    try:
        resp = httpx.post(
            f"{LEAGUE_SERVICE_URL}/internal/matchups/attach-post",
            json={
                "league_id": league_id,
                "vibe_id": vibe_id,
                "user_id": user_id,
                "post_id": post_id,
            },
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return True
        logger.warning(
            "attach_post_to_matchup failed: status=%s body=%s",
            resp.status_code,
            resp.text[:200],
        )
    except Exception as exc:
        logger.warning("attach_post_to_matchup failed for post %s: %s", post_id, exc)
    return False


def register_battle_streak(user_id: str) -> dict:
    """
    Tell user-service a user entered/participated in a battle today,
    advancing their daily battle streak. Fire-and-forget.
    """
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/register-battle",
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        logger.warning("register_battle_streak failed for %s: %s", user_id, exc)
    return {}
