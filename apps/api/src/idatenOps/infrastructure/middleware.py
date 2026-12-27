"""HTTP middleware: request/correlation IDs, security headers, CORS, rate limiting."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from idatenops.infrastructure.logging import bind_log_context, reset_log_context
from idatenops.infrastructure.metrics import get_metrics_registry

_SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _clean_header_id(value: str | None) -> str:
    if value and _SAFE_ID_PATTERN.match(value.strip()):
        return value.strip()
    return str(uuid4())


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach safe request/correlation IDs and record HTTP latency metrics."""

    async def dispatch(self, request: Request, call_next):
        req_id = _clean_header_id(request.headers.get("x-request-id"))
        corr_id = _clean_header_id(request.headers.get("x-correlation-id") or req_id)
        request.state.request_id = req_id
        request.state.correlation_id = corr_id

        tokens = bind_log_context(request_id=req_id, correlation_id=corr_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Correlation-ID"] = corr_id
            return response
        finally:
            duration_ms = (time.perf_counter() - started) * 1000.0
            get_metrics_registry().record_request(
                status_code=status_code,
                duration_ms=duration_ms,
            )
            reset_log_context(tokens)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply baseline defensive HTTP response headers."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy",
            "strict-origin-when-cross-origin",
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=()",
        )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if request.url.scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


class SlidingWindowRateLimiter:
    """Bounded in-memory per-key sliding-window rate limiter.

    Note: In-memory state is process-local. Multi-worker production deployments
    should replace this with a shared distributed store.
    """

    def __init__(self, *, max_requests: int = 120, window_seconds: float = 60.0) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1.0, window_seconds)
        self._lock = Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - bucket[0])))
                return False, retry_after
            bucket.append(ts)
            # Opportunistic cleanup to keep memory bounded.
            if len(self._hits) > 10_000:
                empty_keys = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                for k in empty_keys:
                    self._hits.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply sliding-window rate limiting to sensitive/API routes."""

    def __init__(
        self,
        app,
        *,
        limiter: SlidingWindowRateLimiter,
        sensitive_limiter: SlidingWindowRateLimiter | None = None,
        enabled: bool = True,
    ) -> None:
        super().__init__(app)
        self.limiter = limiter
        self.sensitive_limiter = sensitive_limiter or SlidingWindowRateLimiter(
            max_requests=max(1, min(30, limiter.max_requests)),
            window_seconds=limiter.window_seconds,
        )
        self.enabled = enabled

    async def dispatch(self, request: Request, call_next):
        if (
            not self.enabled
            or request.method == "OPTIONS"
            or request.url.path in {"/health", "/health/ready"}
        ):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        path = request.url.path
        is_sensitive = path.startswith(
            (
                "/api/v1/auth/",
                "/api/v1/assistant/voice",
                "/api/v1/dealerships/register",
            )
        )
        active_limiter = self.sensitive_limiter if is_sensitive else self.limiter
        bucket_key = f"{client_ip}:{'sensitive' if is_sensitive else 'general'}"
        allowed, retry_after = active_limiter.allow(bucket_key)
        if not allowed:
            req_id = getattr(request.state, "request_id", None)
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": "Too many requests. Please slow down and try again.",
                        "request_id": req_id,
                        "details": {"retry_after_seconds": retry_after},
                    }
                },
            )
        return await call_next(request)


def configure_cors(app: FastAPI, *, allowed_origins: tuple[str, ...]) -> None:
    """Attach explicit CORS policy without wildcard credentials."""
    if not allowed_origins:
        return
    allow_credentials = "*" not in allowed_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(allowed_origins),
        allow_credentials=allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Request-ID",
            "X-Correlation-ID",
            "X-Tenant-ID",
        ],
        expose_headers=[
            "Retry-After",
            "X-Request-ID",
            "X-Correlation-ID",
        ],
    )
