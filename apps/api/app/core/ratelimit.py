"""In-process rate limiting.

Good enough for a single-node deployment. With multiple workers or pods this
becomes per-process; swap in Redis before scaling horizontally.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from app.core.errors import RateLimited

_WINDOWS: dict[str, deque[float]] = defaultdict(deque)
_MAX_KEYS = 20_000


def hit(key: str, *, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
    now = time.monotonic()
    if len(_WINDOWS) > _MAX_KEYS:
        _WINDOWS.clear()
    bucket = _WINDOWS[key]
    while bucket and now - bucket[0] > window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        retry_after = max(1, int(window_seconds - (now - bucket[0])))
        return False, retry_after
    bucket.append(now)
    return True, 0


def enforce(key: str, *, limit: int, window_seconds: int = 60) -> None:
    allowed, retry_after = hit(key, limit=limit, window_seconds=window_seconds)
    if not allowed:
        raise RateLimited(
            "Too many requests. Please wait a moment and try again.",
            details={"retry_after_seconds": retry_after},
        )


def client_key(request, scope: str) -> str:  # noqa: ANN001 - Request
    forwarded = request.headers.get("x-forwarded-for")
    ip = forwarded.split(",")[0].strip() if forwarded else (
        request.client.host if request.client else "unknown"
    )
    return f"{scope}:{ip}"
