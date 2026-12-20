"""MVP email+password signup/login routes issuing HS256 JWTs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import get_auth_repository, get_cached_jwt_secret
from app.core.auth import hash_password, sign_hs256_jwt, verify_password
from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.repositories.auth_repository import AuthAccount, AuthRepository
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest
from app.schemas.common import format_utc_iso, utc_now

router = APIRouter(prefix="/auth", tags=["auth"])

_TOKEN_TTL_SECONDS = 86400  # 24 hours


def _issue_token(
    request: Request,
    settings: Settings,
    *,
    user_id: str,
    role: str,
) -> str:
    if settings.AUTH_MODE == "jwt_hs256":
        secret = get_cached_jwt_secret(request, settings)
        return sign_hs256_jwt(
            subject=user_id,
            secret=secret,
            role=role,
            ttl_seconds=_TOKEN_TTL_SECONDS,
        )
    if settings.AUTH_MODE == "local_dev":
        # Strictly guarded by Settings validator (APP_ENV='local' only).
        return f"dev-{user_id}"
    raise ServiceUnavailableError(
        f"Auth token issuance is unavailable when AUTH_MODE='{settings.AUTH_MODE}'."
    )


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a volunteer account and issue an access token",
)
def signup(
    payload: SignupRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    auth_repo: AuthRepository = Depends(get_auth_repository),
) -> AuthResponse:
    if settings.AUTH_MODE not in {"jwt_hs256", "local_dev"}:
        raise ServiceUnavailableError(
            f"Auth signup is unavailable when AUTH_MODE='{settings.AUTH_MODE}'."
        )

    user_id = f"vol-{uuid.uuid4().hex[:16]}"
    account = AuthAccount(
        user_id=user_id,
        email=payload.email,
        password_hash=hash_password(payload.password),
        name=payload.name,
        role="volunteer",
        created_at=format_utc_iso(utc_now()),
    )
    auth_repo.create_account(account)
    token = _issue_token(request, settings, user_id=account.user_id, role=account.role)
    return AuthResponse(
        access_token=token,
        expires_in_seconds=_TOKEN_TTL_SECONDS,
        user_id=account.user_id,
        email=account.email,
        name=account.name,
        role=account.role,
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Authenticate a volunteer account and issue an access token",
)
def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    auth_repo: AuthRepository = Depends(get_auth_repository),
) -> AuthResponse:
    if settings.AUTH_MODE not in {"jwt_hs256", "local_dev"}:
        raise ServiceUnavailableError(
            f"Auth login is unavailable when AUTH_MODE='{settings.AUTH_MODE}'."
        )

    account = auth_repo.get_by_email(payload.email)
    if account is None or not verify_password(payload.password, account.password_hash):
        raise UnauthorizedError("Invalid email or password.")

    token = _issue_token(request, settings, user_id=account.user_id, role=account.role)
    return AuthResponse(
        access_token=token,
        expires_in_seconds=_TOKEN_TTL_SECONDS,
        user_id=account.user_id,
        email=account.email,
        name=account.name,
        role=account.role,
    )
