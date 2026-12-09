from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.auth.jwt import AuthenticatedUser, current_user
from app.config.settings import Settings, get_settings
from app.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Liveness and version endpoint."""
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )


@router.get("/api/v1/health", response_model=HealthResponse)
def api_v1_health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Versioned liveness endpoint matching API.md base path."""
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )


@router.get("/api/v1/auth/me")
def get_me(user: AuthenticatedUser = Depends(current_user)) -> dict:
    """Return authenticated user claims (verifies Supabase JWT middleware)."""
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
    }
