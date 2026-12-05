"""Sliding-window per-IP rate-limit dependency shim.

Shares canonical client IP resolution with `driftguard.core.ratelimit` while
preserving per-minute + per-hour sliding window semantics for heavy endpoints
such as `/api/v1/scans/upload` and `/api/v1/ingest`.
"""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

from fastapi import HTTPException, Request

from driftguard.core.ratelimit import extract_client_ip as _ip

# {ip: [timestamps]}
_buckets: dict[str, list[float]] = defaultdict(list)
_lock = Lock()


def rate_limit(*, per_minute: int = 60, per_hour: int = 600):
    """FastAPI dependency callable enforcing per-minute and per-hour ceilings."""

    async def _check(request: Request) -> None:
        ip = _ip(request)
        now = time.monotonic()

        with _lock:
            timestamps = _buckets[ip]
            timestamps[:] = [t for t in timestamps if now - t < 3600]

            per_min_count = sum(1 for t in timestamps if now - t < 60)
            if per_min_count >= per_minute:
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit exceeded: {per_minute} req/min. Retry in 60s.",
                    headers={"Retry-After": "60"},
                )
            if len(timestamps) >= per_hour:
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit exceeded: {per_hour} req/hr. Retry in 3600s.",
                    headers={"Retry-After": "3600"},
                )

            timestamps.append(now)

    return _check
