import logging
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple, TypeVar

from app.errors import AppError

logger = logging.getLogger(__name__)

T = TypeVar("T")

RATE_LIMIT_OR_SERVER_COOLDOWN_S = 60.0
AUTH_ERROR_COOLDOWN_S = 600.0


class ProviderUnavailable(AppError):
    """Raised when no API keys are configured or all keys are cooling down."""

    def __init__(self, provider: str, message: Optional[str] = None) -> None:
        super().__init__(
            code="UPSTREAM_UNAVAILABLE",
            message=message or f"{provider} provider is temporarily unavailable.",
            status_code=503,
            details={"provider": provider},
        )
        self.provider = provider


class KeyStatusError(Exception):
    """Signals an HTTP status failure from a provider call for failover handling."""

    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"Provider returned HTTP {status_code}")
        self.status_code = status_code


def _clean_key(raw: str) -> str:
    val = (raw or "").strip()
    for ch in ('"', "'", "\u201c", "\u201d", "\u2018", "\u2019", "`"):
        val = val.replace(ch, "")
    return val.strip()


def load_provider_keys(provider: str, explicit_keys: Optional[List[str]] = None) -> List[str]:
    """Load keys from explicit list, environment variables, or cached Settings."""
    if explicit_keys is not None:
        return [c for k in explicit_keys if (c := _clean_key(k))]
    prefix = provider.strip().upper()
    keys: List[str] = []
    for idx in range(1, 4):
        val = _clean_key(os.getenv(f"{prefix}_API_KEY_{idx}", ""))
        if val:
            keys.append(val)
    if not keys:
        single = _clean_key(os.getenv(f"{prefix}_API_KEY", ""))
        if single:
            keys.append(single)
    if not keys:
        try:
            from app.config.settings import get_settings

            cfg = get_settings()
            for idx in range(1, 4):
                attr = f"{prefix.lower()}_api_key_{idx}"
                val = _clean_key(str(getattr(cfg, attr, "") or ""))
                if val:
                    keys.append(val)
        except Exception:
            pass
    return keys


class KeyPool:
    """Thread-safe round-robin API key pool with cooldown, failover, and redacted logging."""

    def __init__(
        self,
        provider: str,
        keys: Optional[List[str]] = None,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.provider = provider
        self._keys: List[str] = load_provider_keys(provider, explicit_keys=keys)
        self._time = time_fn
        self._lock = threading.Lock()
        self._idx = 0
        self._cooling_until: Dict[int, float] = {}

    @property
    def size(self) -> int:
        return len(self._keys)

    def update_keys(self, keys: List[str]) -> None:
        cleaned = [k.strip() for k in keys if k and k.strip()]
        with self._lock:
            if cleaned != self._keys:
                self._keys = cleaned
                self._idx = 0
                self._cooling_until.clear()

    def next_key(self) -> Tuple[int, str]:
        """Return `(1_based_key_index, key_value)` or raise `ProviderUnavailable`."""
        with self._lock:
            n = len(self._keys)
            if n == 0:
                raise ProviderUnavailable(self.provider, f"No API keys configured for {self.provider}.")
            now = self._time()
            for offset in range(n):
                pos = (self._idx + offset) % n
                if now >= self._cooling_until.get(pos, 0.0):
                    self._idx = (pos + 1) % n
                    return pos + 1, self._keys[pos]
        raise ProviderUnavailable(
            self.provider,
            f"All {n} {self.provider} API keys are currently in cooldown.",
        )

    def mark_cooling(self, key_num: int, status_code: int) -> float:
        """Put `key_num` (1-based) into cooldown based on HTTP status code."""
        pos = key_num - 1
        duration = AUTH_ERROR_COOLDOWN_S if status_code == 401 else RATE_LIMIT_OR_SERVER_COOLDOWN_S
        with self._lock:
            if 0 <= pos < len(self._keys):
                self._cooling_until[pos] = self._time() + duration
        logger.warning(
            "provider=%s key#%d cooling=%ds reason=http_%d",
            self.provider,
            key_num,
            int(duration),
            status_code,
        )
        return duration

    def execute_with_failover(
        self,
        fn: Callable[[str, int], T],
        max_attempts: int = 3,
    ) -> T:
        """Execute `fn(api_key, key_num)` rotating keys on 429/401/5xx up to `max_attempts`."""
        attempts = min(max_attempts, max(1, self.size))
        last_error: Optional[Exception] = None
        for _ in range(attempts):
            key_num, api_key = self.next_key()
            try:
                return fn(api_key, key_num)
            except KeyStatusError as exc:
                last_error = exc
                if exc.status_code in (401, 429) or 500 <= exc.status_code < 600:
                    self.mark_cooling(key_num, exc.status_code)
                    continue
                raise
        if isinstance(last_error, KeyStatusError):
            raise ProviderUnavailable(
                self.provider,
                f"{self.provider} failed across available keys (last HTTP {last_error.status_code}).",
            ) from last_error
        raise ProviderUnavailable(self.provider)
