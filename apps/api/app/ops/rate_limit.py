import threading
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict

from fastapi import Depends

from app.auth.jwt import AuthenticatedUser, current_user
from app.config.settings import Settings, get_settings
from app.errors import AppError


class SlidingWindowRateLimiter:
    """In-memory per-user sliding-window rate limiter (60s window)."""

    def __init__(self, time_fn: Callable[[], float] = time.monotonic) -> None:
        self._time = time_fn
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, user_id: str, limit_per_min: int) -> None:
        now = self._time()
        cutoff = now - 60.0
        with self._lock:
            q = self._buckets[user_id]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit_per_min:
                raise AppError(
                    "RATE_LIMITED",
                    f"Rate limit exceeded ({limit_per_min} requests/minute). Please retry shortly.",
                    status_code=429,
                    details={"limit_per_min": limit_per_min},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


user_rate_limiter = SlidingWindowRateLimiter()


async def rate_limit_user(
    user: AuthenticatedUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """FastAPI dependency enforcing authenticated user identity + per-user rate limit."""
    user_rate_limiter.check(user.id, settings.rate_limit_per_min)
    return user
