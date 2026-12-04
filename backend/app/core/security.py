# pyright: reportUnknownMemberType=false
"""Password hashing (Argon2id) and JWT session tokens."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

_hasher = PasswordHash((Argon2Hasher(),))  # Argon2id by default
_ALGORITHM = "HS256"


class TokenError(Exception):
    """The session token is missing, malformed, tampered with or expired."""


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    token_version: int


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-ish work even when there is no hash (unknown email)."""
    if password_hash is None:
        _hasher.hash(password)
        return False
    return _hasher.verify(password, password_hash)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.current_hasher.check_needs_rehash(password_hash)


def create_access_token(
    user_id: uuid.UUID,
    token_version: int,
    secret: str,
    *,
    ttl_minutes: int,
    now: datetime | None = None,
) -> str:
    issued = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "iat": issued,
        "exp": issued + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(payload, secret, algorithm=_ALGORITHM)


def decode_access_token(token: str, secret: str) -> TokenClaims:
    try:
        data = jwt.decode(
            token,
            secret,
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "ver", "iat", "exp"]},
        )
        return TokenClaims(user_id=uuid.UUID(data["sub"]), token_version=int(data["ver"]))
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise TokenError("invalid token") from exc
