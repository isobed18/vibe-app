"""
Prometheus metrics for the service.

Exposes:
  - vibe_http_requests_total{service, method, path, status}
  - vibe_http_request_duration_seconds{service, method, path}
  - vibe_http_requests_in_progress{service}

`setup_metrics(app, service_name)` registers the middleware and a GET /metrics
endpoint. Route templates (e.g. /posts/{post_id}) are used as the `path` label
to keep cardinality bounded; unmatched paths are reported as "unmatched".
"""
from __future__ import annotations

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.routing import Match

REQUEST_COUNT = Counter(
    "vibe_http_requests_total",
    "Total HTTP requests",
    ["service", "method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "vibe_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["service", "method", "path"],
    buckets=(0.005, 0.025, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)
IN_PROGRESS = Gauge(
    "vibe_http_requests_in_progress",
    "In-flight HTTP requests",
    ["service"],
)


def _route_template(request: Request) -> str:
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return getattr(route, "path", request.url.path)
    return "unmatched"


class MetricsMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service_name: str):
        super().__init__(app)
        self.service_name = service_name

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/metrics":
            return await call_next(request)
        path = _route_template(request)
        IN_PROGRESS.labels(self.service_name).inc()
        start = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            elapsed = time.perf_counter() - start
            IN_PROGRESS.labels(self.service_name).dec()
            REQUEST_COUNT.labels(self.service_name, request.method, path, status).inc()
            REQUEST_LATENCY.labels(self.service_name, request.method, path).observe(elapsed)


def setup_metrics(app: FastAPI, service_name: str) -> None:
    app.add_middleware(MetricsMiddleware, service_name=service_name)

    @app.get("/metrics", tags=["ops"], include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
