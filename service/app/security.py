"""Password hashing (bcrypt, N6) and JWT access tokens (F2)."""
from __future__ import annotations

from datetime import timedelta

import bcrypt
import jwt

from .errors import ApiError
from .timeutil import utcnow

ALGORITHM = "HS256"
# Used so that login with an unknown e-mail takes about as long as a wrong password.
_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=12))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str | None) -> bool:
    candidate = password.encode("utf-8")
    if len(candidate) > 72:
        return False
    try:
        stored = password_hash.encode("ascii") if password_hash else _DUMMY_HASH
        ok = bcrypt.checkpw(candidate, stored)
    except ValueError:       # e.g. the M1 seed placeholder is not a valid hash
        bcrypt.checkpw(candidate, _DUMMY_HASH)
        return False
    return ok and password_hash is not None


def create_token(user_id: str, role: str, secret: str, ttl_seconds: int) -> str:
    now = utcnow()
    payload = {"sub": str(user_id), "role": role, "iat": now, "exp": now + timedelta(seconds=ttl_seconds)}
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str) -> dict:
    try:
        return jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "TOKEN_EXPIRED", "Your session expired. Please log in again.")
    except jwt.InvalidTokenError:
        raise ApiError(401, "INVALID_TOKEN", "Invalid access token. Please log in again.")
