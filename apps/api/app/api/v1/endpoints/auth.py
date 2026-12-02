from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from stark_shared_types import User

from app.api.deps import AuthenticatedContext, get_current_auth, require_csrf
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.db.models import UserModel, UserSessionModel
from app.db.session import get_db
from app.schemas.auth import AuthSessionResponse, LoginRequest, RegisterRequest
from app.services.rate_limit import enforce_auth_rate_limit

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_schema(user: UserModel) -> User:
    return User(
        id=user.id,
        email=user.email,
        displayName=user.display_name,
        isActive=user.is_active,
        createdAt=user.created_at,
        updatedAt=user.updated_at,
    )


def _issue_session(
    *,
    db: Session,
    user: UserModel,
    request: Request,
    response: Response,
) -> AuthSessionResponse:
    settings = get_settings()
    raw_token = generate_session_token()
    csrf_token = generate_csrf_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.SESSION_TTL_HOURS)

    session_record = UserSessionModel(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        csrf_token=csrf_token,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
        expires_at=expires_at,
    )
    db.add(session_record)
    db.commit()

    max_age = settings.SESSION_TTL_HOURS * 3600
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )

    return AuthSessionResponse(
        user=_to_user_schema(user),
        csrfToken=csrf_token,
        expiresAt=expires_at,
    )


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    enforce_auth_rate_limit(request, "register")

    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(UserModel).where(UserModel.email == normalized_email))
    if existing is not None:
        raise AppError(
            "An account with this email already exists.",
            code="EMAIL_ALREADY_EXISTS",
            status_code=409,
        )

    user = UserModel(
        email=normalized_email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    return _issue_session(db=db, user=user, request=request, response=response)


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    summary="Authenticate user and start session",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    enforce_auth_rate_limit(request, "login")

    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(UserModel).where(UserModel.email == normalized_email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            "Invalid email or password.",
            code="INVALID_CREDENTIALS",
            status_code=401,
        )
    if not user.is_active:
        raise AppError(
            "This user account has been deactivated.",
            code="ACCOUNT_DISABLED",
            status_code=403,
        )

    return _issue_session(db=db, user=user, request=request, response=response)


@router.post(
    "/logout",
    summary="Revoke current session and clear auth cookies",
)
def logout(
    response: Response,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    auth.session.revoked_at = datetime.now(timezone.utc)
    db.add(auth.session)
    db.commit()

    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=settings.CSRF_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.get(
    "/me",
    response_model=AuthSessionResponse,
    summary="Get current authenticated user and session metadata",
)
def me(
    response: Response,
    auth: AuthenticatedContext = Depends(get_current_auth),
) -> AuthSessionResponse:
    settings = get_settings()
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=auth.session.csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    return AuthSessionResponse(
        user=_to_user_schema(auth.user),
        csrfToken=auth.session.csrf_token,
        expiresAt=auth.session.expires_at,
    )
