"""Canonical rate-limiting module (token-bucket + sliding-window).

Supports thread-safe in-process rate limiting out of the box (zero Redis
required for local/self-hosted setups) and exports standard FastAPI
dependencies for webhooks, auth, metrics, and manual scan uploads.
"""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

from fastapi import Depends, HTTPException, Request, status

from driftguard.core.logging import log


def extract_client_ip(request: Request) -> str:
    """Resolve client IP from X-Forwarded-For (first hop) or socket peer."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


class _InProcBucket:
    """Thread-safe token bucket per key, in process memory."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = defaultdict(lambda: (0.0, 0.0))
        self._lock = Lock()

    def is_allowed(self, key: str, *, rate: float, burst: int) -> bool:
        with self._lock:
            tokens, last = self._buckets[key]
            now = time.monotonic()
            elapsed = now - last
            tokens = min(burst, tokens + elapsed * rate)
            if tokens < 1:
                self._buckets[key] = (tokens, now)
                return False
            self._buckets[key] = (tokens - 1, now)
            return True

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


_bucket = _InProcBucket()


def rate_limit(requests_per_minute: int = 60, burst: int | None = None):
    """FastAPI `Depends(...)` wrapper using token-bucket semantics per (IP, path)."""
    _burst = burst or requests_per_minute

    async def _check(request: Request) -> None:
        ip = extract_client_ip(request)
        key = f"{ip}:{request.url.path}"
        allowed = _bucket.is_allowed(key, rate=requests_per_minute / 60.0, burst=_burst)
        if not allowed:
            log.warning("rate_limited", ip=ip, path=request.url.path)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": "10"},
            )

    return Depends(_check)


# Pre-built dependency instances
WebhookRateLimit = rate_limit(requests_per_minute=120, burst=30)
AuthRateLimit = rate_limit(requests_per_minute=20, burst=5)
ApiRateLimit = rate_limit(requests_per_minute=300, burst=60)
MetricsRateLimit = rate_limit(requests_per_minute=60, burst=15)
