from functools import lru_cache
from typing import Optional

from supabase import Client, create_client

from app.config.settings import Settings, get_settings
from app.errors import AppError


@lru_cache(maxsize=1)
def _create_service_client(url: str, service_role_key: str) -> Client:
    return create_client(url, service_role_key)


def get_supabase_client(settings: Optional[Settings] = None) -> Optional[Client]:
    """Return a Supabase service-role client, or None if not configured."""
    cfg = settings or get_settings()
    url = cfg.supabase_url.strip()
    key = cfg.supabase_service_role_key.strip()
    if not url or not key:
        return None
    return _create_service_client(url, key)


def require_supabase_client(settings: Optional[Settings] = None) -> Client:
    """Return configured Supabase service-role client or raise UPSTREAM_UNAVAILABLE."""
    client = get_supabase_client(settings)
    if client is None:
        raise AppError(
            "UPSTREAM_UNAVAILABLE",
            "Supabase service client is not configured.",
            status_code=503,
        )
    return client
