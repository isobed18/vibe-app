"""
Resilient inter-service HTTP client: retries with exponential backoff and a
per-host circuit breaker.

Why a circuit breaker in a course project? It demonstrates the standard
microservice failure-isolation pattern: when a downstream service (user-service,
the GPU ML helper, ...) starts failing, we stop hammering it for a cool-down
window and fail fast instead of stacking up timed-out requests.

Usage:
    from ai_svc.core.http_client import resilient_get, resilient_post

    resp = resilient_get(url, timeout=5.0)         # retried up to 3 attempts
    resp = resilient_post(url, json=payload)       # retried only on connect errors
"""
from __future__ import annotations

import logging
import random
import threading
import time
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("vibe.ai.http")

# ── Circuit breaker ────────────────────────────────────────────────────────────
FAILURE_THRESHOLD = 5        # consecutive failures before the circuit opens
OPEN_SECONDS = 15.0          # how long the circuit stays open before a retry probe


class CircuitOpenError(RuntimeError):
    """Raised when a request is rejected because the host's circuit is open."""


class _Circuit:
    def __init__(self) -> None:
        self.failures = 0
        self.opened_at: float | None = None
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            if self.opened_at is None:
                return True
            if time.monotonic() - self.opened_at >= OPEN_SECONDS:
                # Half-open: let one probe request through.
                self.opened_at = None
                self.failures = FAILURE_THRESHOLD - 1
                return True
            return False

    def record_success(self) -> None:
        with self.lock:
            self.failures = 0
            self.opened_at = None

    def record_failure(self, host: str) -> None:
        with self.lock:
            self.failures += 1
            if self.failures >= FAILURE_THRESHOLD and self.opened_at is None:
                self.opened_at = time.monotonic()
                logger.warning("Circuit OPEN for %s (%d consecutive failures, cooling %ss)",
                               host, self.failures, OPEN_SECONDS)


_circuits: dict[str, _Circuit] = {}
_circuits_lock = threading.Lock()


def _circuit_for(url: str) -> tuple[str, _Circuit]:
    host = urlparse(url).netloc or url
    with _circuits_lock:
        if host not in _circuits:
            _circuits[host] = _Circuit()
        return host, _circuits[host]


def circuit_states() -> dict[str, dict]:
    """Snapshot for health/diagnostics endpoints."""
    out = {}
    with _circuits_lock:
        for host, c in _circuits.items():
            out[host] = {
                "state": "open" if c.opened_at is not None else "closed",
                "consecutive_failures": c.failures,
            }
    return out


# ── Retrying request ──────────────────────────────────────────────────────────
def _request(
    method: str,
    url: str,
    *,
    retries: int,
    retry_on_status: tuple[int, ...] = (502, 503, 504),
    backoff_base: float = 0.25,
    **kwargs,
) -> httpx.Response:
    host, circuit = _circuit_for(url)
    if not circuit.allow():
        raise CircuitOpenError(f"Circuit open for {host}; request rejected")

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = httpx.request(method, url, **kwargs)
            if resp.status_code in retry_on_status and attempt < retries:
                logger.warning("%s %s → %d, retrying (%d/%d)",
                               method, url, resp.status_code, attempt + 1, retries)
            else:
                if resp.status_code < 500:
                    circuit.record_success()
                else:
                    circuit.record_failure(host)
                return resp
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
            last_exc = exc
            circuit.record_failure(host)
            if not circuit.allow():
                raise
            if attempt >= retries:
                raise
            logger.warning("%s %s failed (%s), retrying (%d/%d)",
                           method, url, type(exc).__name__, attempt + 1, retries)
        # Exponential backoff with jitter.
        time.sleep(backoff_base * (2 ** attempt) * (0.7 + random.random() * 0.6))

    raise last_exc or RuntimeError(f"request to {url} failed")


def resilient_get(url: str, *, retries: int = 2, **kwargs) -> httpx.Response:
    """GET with retries (idempotent — safe to retry on 5xx and connect errors)."""
    return _request("GET", url, retries=retries, **kwargs)


def resilient_post(url: str, *, retries: int = 1, **kwargs) -> httpx.Response:
    """POST with conservative retries (connect-level failures only by default)."""
    return _request("POST", url, retries=retries, retry_on_status=(), **kwargs)
