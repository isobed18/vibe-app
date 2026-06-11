"""
Optional Redis-backed response cache, shared across ai-service replicas.

When the ai-service is scaled horizontally (docker compose --scale ai-service=N)
each replica would otherwise recompute the same expensive Outfit Transformer
recommendation. A shared Redis cache makes the scale-out story coherent: any
replica can serve a hit produced by another.

Degrades gracefully: if REDIS_URL is unset or Redis is unreachable, every call
becomes a no-op and the service keeps working (cache-aside pattern).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from typing import Any, Optional

logger = logging.getLogger("vibe.ai.cache")

REDIS_URL = os.environ.get("REDIS_URL", "")
DEFAULT_TTL = int(os.environ.get("RECOMMENDATION_CACHE_TTL", "600"))

_client: Any = None
_disabled = False


def _get_client():
    global _client, _disabled
    if _disabled or not REDIS_URL:
        return None
    if _client is not None:
        return _client
    try:
        import redis

        _client = redis.Redis.from_url(REDIS_URL, socket_timeout=1.0, socket_connect_timeout=1.0)
        _client.ping()
        logger.info("Recommendation cache connected: %s", REDIS_URL)
        return _client
    except Exception as exc:
        logger.warning("Redis unavailable (%s); recommendation cache disabled", exc)
        _client = None
        _disabled = True
        return None


def cache_status() -> str:
    if not REDIS_URL:
        return "not_configured"
    return "disabled" if _disabled else "enabled"


def make_key(prefix: str, **parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str)
    return f"vibe:{prefix}:{hashlib.sha256(raw.encode()).hexdigest()[:24]}"


def get_json(key: str) -> Optional[dict]:
    client = _get_client()
    if client is None:
        return None
    try:
        value = client.get(key)
        return json.loads(value) if value else None
    except Exception as exc:
        logger.warning("cache get failed: %s", exc)
        return None


def set_json(key: str, value: dict, ttl: int = DEFAULT_TTL) -> None:
    client = _get_client()
    if client is None:
        return
    try:
        client.setex(key, ttl, json.dumps(value, default=str))
    except Exception as exc:
        logger.warning("cache set failed: %s", exc)


def invalidate_prefix(prefix: str) -> None:
    """Best-effort invalidation (used when the user's wardrobe changes)."""
    client = _get_client()
    if client is None:
        return
    try:
        for key in client.scan_iter(match=f"vibe:{prefix}:*", count=200):
            client.delete(key)
    except Exception as exc:
        logger.warning("cache invalidate failed: %s", exc)
