"""
Lightweight in-process rate limiting — no external dependencies.

Uses a per-key sliding window of timestamps. Suitable for a single-instance
deployment / demo. For a horizontally-scaled production deployment, swap the
backing store for Redis (the public interface stays the same).

Two usage patterns are supported:
  • register: every request counts — `hit_or_raise()` as a route dependency.
  • login: only FAILED attempts count — `record()` on bad credentials,
    `clear()` on success, `check()` before processing. This protects against
    password brute-force without locking out legitimate users.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    def __init__(self, max_hits: int, window_seconds: int):
        self.max_hits = max_hits
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, dq: deque, now: float) -> None:
        cutoff = now - self.window
        while dq and dq[0] < cutoff:
            dq.popleft()

    def _retry_after(self, dq: deque, now: float) -> int:
        return max(1, int(dq[0] + self.window - now) + 1)

    def check(self, key: str) -> None:
        """Raise 429 if the key is already at/over the limit. Does not record."""
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            if len(dq) >= self.max_hits:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many attempts. Please try again later.",
                    headers={"Retry-After": str(self._retry_after(dq, now))},
                )

    def record(self, key: str) -> None:
        """Record one hit for the key."""
        now = time.monotonic()
        with self._lock:
            self._hits[key].append(now)

    def hit_or_raise(self, key: str) -> None:
        """Record a hit and raise 429 if it exceeds the limit (every call counts)."""
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            if len(dq) >= self.max_hits:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many attempts. Please try again later.",
                    headers={"Retry-After": str(self._retry_after(dq, now))},
                )
            dq.append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


def client_ip(request: Request) -> str:
    """Resolve the real client IP, honouring the nginx X-Forwarded-For header."""
    fwd = request.headers.get("X-Forwarded-For")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def make_ip_limiter(limiter: SlidingWindowRateLimiter):
    """Build a FastAPI dependency that rate-limits every request by client IP."""
    def dependency(request: Request) -> None:
        limiter.hit_or_raise(f"{request.url.path}:{client_ip(request)}")
    return dependency


# ── Shared limiter instances ──────────────────────────────────────────────────
# Registration: spam-bot protection. Kept generous so legitimate bursts from a
# shared NAT / office network (and the integration test suite, which registers
# many users per run) aren't blocked, while still stopping automated abuse.
register_limiter = SlidingWindowRateLimiter(max_hits=100, window_seconds=300)
# Login: tracks FAILED attempts only (brute-force protection).
login_fail_limiter = SlidingWindowRateLimiter(max_hits=8, window_seconds=300)
