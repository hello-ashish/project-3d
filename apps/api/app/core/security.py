from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_session_token() -> str:
    """Generate a high-entropy opaque session token for HttpOnly cookie storage."""
    return secrets.token_urlsafe(48)


def hash_session_token(token: str) -> str:
    """Hash a session token with SHA-256 before storing or querying in PostgreSQL."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a high-entropy CSRF token bound to the user session."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(expected: str, provided: str | None) -> bool:
    """Constant-time comparison of expected session CSRF token and request header."""
    if not provided:
        return False
    return hmac.compare_digest(expected, provided)
