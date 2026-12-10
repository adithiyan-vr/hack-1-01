import asyncio
import threading
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple, TypeVar

T = TypeVar("T")


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float
    hard_expires_at: float


class TTLCache:
    """Thread-safe in-process TTL cache with optional stale-while-revalidate fallback."""

    def __init__(self, time_fn: Callable[[], float] = time.monotonic) -> None:
        self._time = time_fn
        self._store: Dict[str, _CacheEntry] = {}
        self._lock = threading.RLock()
        self._hits = 0
        self._stale_hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Return fresh cached value or None if missing/expired."""
        now = self._time()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            if now < entry.expires_at:
                self._hits += 1
                return entry.value
            if now >= entry.hard_expires_at:
                self._store.pop(key, None)
            self._misses += 1
            return None

    def get_with_meta(self, key: str) -> Tuple[Optional[Any], bool, bool]:
        """Return (value, is_stale, found) supporting stale fallback up to hard_expires_at."""
        now = self._time()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None, False, False
            if now < entry.expires_at:
                self._hits += 1
                return entry.value, False, True
            if now < entry.hard_expires_at:
                self._stale_hits += 1
                return entry.value, True, True
            self._store.pop(key, None)
            self._misses += 1
            return None, False, False

    def set(
        self,
        key: str,
        value: Any,
        ttl_seconds: float,
        stale_ttl_seconds: Optional[float] = None,
    ) -> Any:
        """Store a value with fresh TTL and optional stale grace window."""
        now = self._time()
        ttl = max(0.0, float(ttl_seconds))
        hard_ttl = max(ttl, float(stale_ttl_seconds)) if stale_ttl_seconds is not None else ttl
        with self._lock:
            self._store[key] = _CacheEntry(
                value=value,
                expires_at=now + ttl,
                hard_expires_at=now + hard_ttl,
            )
        return value

    def get_or_set(
        self,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], T],
        stale_ttl_seconds: Optional[float] = None,
    ) -> Tuple[T, bool, bool]:
        """Return (value, is_stale, from_cache), falling back to stale value if loader fails."""
        cached, is_stale, found = self.get_with_meta(key)
        if found and not is_stale:
            return cached, False, True

        try:
            fresh = loader()
            self.set(key, fresh, ttl_seconds, stale_ttl_seconds=stale_ttl_seconds)
            return fresh, False, False
        except Exception:
            if found and cached is not None:
                return cached, True, True
            raise

    async def aget_or_set(
        self,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], Awaitable[T]],
        stale_ttl_seconds: Optional[float] = None,
    ) -> Tuple[T, bool, bool]:
        """Async variant of get_or_set with stale fallback on loader failure."""
        cached, is_stale, found = self.get_with_meta(key)
        if found and not is_stale:
            return cached, False, True

        try:
            res = loader()
            if asyncio.iscoroutine(res) or isinstance(res, Awaitable):
                fresh = await res
            else:
                fresh = res  # type: ignore[assignment]
            self.set(key, fresh, ttl_seconds, stale_ttl_seconds=stale_ttl_seconds)
            return fresh, False, False
        except Exception:
            if found and cached is not None:
                return cached, True, True
            raise

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def invalidate(self, key: str) -> None:
        self.delete(key)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._stale_hits = 0
            self._misses = 0

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {
                "size": len(self._store),
                "hits": self._hits,
                "stale_hits": self._stale_hits,
                "misses": self._misses,
            }


app_cache = TTLCache()
