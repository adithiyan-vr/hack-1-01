from functools import lru_cache
from typing import Any, Dict, Optional

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from pydantic import BaseModel, Field

from app.config.settings import Settings, get_settings
from app.errors import AppError

_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Authenticated Supabase user extracted from verified JWT claims."""

    id: str
    email: Optional[str] = None
    role: Optional[str] = "authenticated"
    claims: Dict[str, Any] = Field(default_factory=dict)


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True)


def verify_supabase_jwt(token: str, settings: Optional[Settings] = None) -> AuthenticatedUser:
    """Verify a Supabase JWT using HS256 secret or JWKS endpoint and return user identity."""
    cfg = settings or get_settings()
    token = (token or "").strip()
    if not token:
        raise AppError("UNAUTHENTICATED", "Missing authentication token.", status_code=401)

    # Local development convenience ONLY when Supabase credentials are not configured
    if (
        cfg.app_env.lower() == "development"
        and not cfg.supabase_jwt_secret.strip()
        and not cfg.supabase_url.strip()
        and token.startswith("mock-jwt-")
    ):
        uid = token[len("mock-jwt-") :].strip() or "demo-user-aarav"
        return AuthenticatedUser(
            id=uid,
            email="aarav@signaldesk.local",
            role="authenticated",
            claims={"sub": uid, "mode": "local_dev_demo"},
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise AppError("UNAUTHENTICATED", "Malformed authentication token.", status_code=401) from exc

    alg = str(header.get("alg", "HS256")).upper()

    try:
        if alg.startswith("HS"):
            secret = cfg.supabase_jwt_secret.strip()
            if not secret:
                raise AppError(
                    "UNAUTHENTICATED",
                    "Supabase JWT secret is not configured on the server.",
                    status_code=401,
                )
            payload = jwt.decode(
                token,
                secret,
                algorithms=[alg],
                options={"verify_aud": False},
            )
        else:
            supabase_url = cfg.supabase_url.strip().rstrip("/")
            if not supabase_url:
                raise AppError(
                    "UNAUTHENTICATED",
                    "Supabase URL is not configured for JWKS verification.",
                    status_code=401,
                )
            jwk_client = _get_jwk_client(f"{supabase_url}/auth/v1/.well-known/jwks.json")
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                options={"verify_aud": False},
            )
    except AppError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise AppError("UNAUTHENTICATED", "Authentication token has expired.", status_code=401) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError("UNAUTHENTICATED", "Invalid authentication token.", status_code=401) from exc
    except Exception as exc:
        raise AppError("UNAUTHENTICATED", "Unable to verify authentication token.", status_code=401) from exc

    aud = payload.get("aud")
    if aud is not None:
        valid_aud = (isinstance(aud, str) and aud == "authenticated") or (
            isinstance(aud, list) and "authenticated" in aud
        )
        if not valid_aud:
            raise AppError("UNAUTHENTICATED", "Invalid token audience.", status_code=401)

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str):
        raise AppError("UNAUTHENTICATED", "Token missing subject claim.", status_code=401)

    return AuthenticatedUser(
        id=sub,
        email=payload.get("email"),
        role=payload.get("role", "authenticated"),
        claims=payload,
    )


async def current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """FastAPI dependency enforcing valid Supabase Bearer JWT authentication."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError("UNAUTHENTICATED", "Authorization Bearer token is required.", status_code=401)
    return verify_supabase_jwt(credentials.credentials, settings=settings)
