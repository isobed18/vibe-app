"""
Shared middleware: request logging, request-ID propagation, global error handler.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("vibe.content")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


class LoggingMiddleware(BaseHTTPMiddleware):
    """Log every request with timing and status code."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        req_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            elapsed = (time.perf_counter() - start) * 1000
            logger.error(
                "[%s] %s %s — UNHANDLED %.1fms %s",
                req_id, request.method, request.url.path, elapsed, exc,
            )
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error"},
            )
        elapsed = (time.perf_counter() - start) * 1000
        logger.info(
            "[%s] %s %s — %d %.1fms",
            req_id, request.method, request.url.path, response.status_code, elapsed,
        )
        response.headers["X-Request-ID"] = req_id
        return response


def add_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers that return clean JSON."""

    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    async def http_exc(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request: Request, exc: RequestValidationError):
        errors = []
        for e in exc.errors():
            field = ".".join(str(x) for x in e.get("loc", []))
            errors.append({"field": field, "message": e["msg"]})
        return JSONResponse(
            status_code=422,
            content={"detail": "Validation error", "errors": errors},
        )

    @app.exception_handler(Exception)
    async def generic_exc(request: Request, exc: Exception):
        logger.exception("Unhandled exception: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )
