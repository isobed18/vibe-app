"""
Expo Push Notification utility.

Uses the Expo Push API: https://docs.expo.dev/push-notifications/sending-notifications/
POST https://exp.host/--/api/v2/push/send

Call send_push() from any endpoint that wants to deliver a real-time push.
Fire-and-forget: failures are logged, never crash the caller.
"""
from __future__ import annotations

import logging
from typing import List, Optional

import httpx

logger = logging.getLogger("vibe.push")

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def send_push(
    tokens: List[str],
    title: str,
    body: str,
    data: Optional[dict] = None,
    sound: str = "default",
) -> bool:
    """
    Send a push notification to one or more Expo push tokens.
    Returns True if the request succeeded, False otherwise.
    Tokens that are empty/None are filtered out silently.
    """
    valid_tokens = [t for t in tokens if t and t.startswith("ExponentPushToken")]
    if not valid_tokens:
        return False

    messages = [
        {
            "to": token,
            "sound": sound,
            "title": title,
            "body": body,
            "data": data or {},
        }
        for token in valid_tokens
    ]

    try:
        resp = httpx.post(
            EXPO_PUSH_URL,
            json=messages,
            headers={
                "Accept": "application/json",
                "Accept-Encoding": "gzip, deflate",
                "Content-Type": "application/json",
            },
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            result = resp.json()
            # Check for individual errors in the response
            errors = [
                r for r in result.get("data", [])
                if r.get("status") == "error"
            ]
            if errors:
                logger.warning("Expo push partial errors: %s", errors)
            return True
        else:
            logger.warning("Expo push HTTP %s: %s", resp.status_code, resp.text[:200])
    except Exception as exc:
        logger.warning("send_push failed: %s", exc)
    return False


def send_push_to_user(db, user_id: str, title: str, body: str, data: Optional[dict] = None) -> bool:
    """
    Look up the user's push_token from DB and send a notification.
    Convenience wrapper for single-user push.
    """
    from user_svc.models.user import User
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.push_token:
        return False
    return send_push([user.push_token], title, body, data)
