from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import hash_session_token, verify_csrf_token
from app.db.models import UserModel, UserSessionModel
from app.db.session import get_db


@dataclass(frozen=True)
class AuthenticatedContext:
    user: UserModel
    session: UserSessionModel


def get_current_auth(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthenticatedContext:
    settings = get_settings()
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        raise AppError(
            "Authentication required.",
            code="UNAUTHENTICATED",
            status_code=401,
        )

    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    stmt = (
        select(UserSessionModel, UserModel)
        .join(UserModel, UserSessionModel.user_id == UserModel.id)
        .where(
            UserSessionModel.token_hash == token_hash,
            UserSessionModel.revoked_at.is_(None),
            UserSessionModel.expires_at > now,
            UserModel.is_active.is_(True),
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        raise AppError(
            "Session is invalid or expired.",
            code="INVALID_SESSION",
            status_code=401,
        )

    session_model, user_model = row
    return AuthenticatedContext(user=user_model, session=session_model)


def get_current_user(
    auth: AuthenticatedContext = Depends(get_current_auth),
) -> UserModel:
    return auth.user


def require_csrf(
    request: Request,
    auth: AuthenticatedContext = Depends(get_current_auth),
) -> AuthenticatedContext:
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        provided = request.headers.get("X-CSRF-Token")
        if not verify_csrf_token(auth.session.csrf_token, provided):
            raise AppError(
                "Invalid or missing CSRF token.",
                code="CSRF_VALIDATION_FAILED",
                status_code=403,
            )
    return auth
