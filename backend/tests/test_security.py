# pyright: reportUnknownMemberType=false
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

SECRET = "unit-test-secret-with-enough-length-0123"


def test_hash_is_argon2id_and_verifies() -> None:
    h = hash_password("correct horse battery")
    assert h.startswith("$argon2id$")
    assert "correct horse" not in h
    assert verify_password("correct horse battery", h) is True
    assert verify_password("wrong password!!", h) is False


def test_verify_against_dummy_hash_is_false() -> None:
    assert verify_password("whatever-password", None) is False


def test_token_roundtrip() -> None:
    uid = uuid.uuid4()
    token = create_access_token(uid, 3, SECRET, ttl_minutes=5)
    claims = decode_access_token(token, SECRET)
    assert claims.user_id == uid
    assert claims.token_version == 3


def test_expired_token_rejected() -> None:
    uid = uuid.uuid4()
    past = datetime.now(UTC) - timedelta(minutes=10)
    token = create_access_token(uid, 0, SECRET, ttl_minutes=5, now=past)
    with pytest.raises(TokenError):
        decode_access_token(token, SECRET)


def test_tampered_token_rejected() -> None:
    token = create_access_token(uuid.uuid4(), 0, SECRET, ttl_minutes=5)
    head, payload, sig = token.split(".")
    forged = ".".join([head, payload, sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")])
    with pytest.raises(TokenError):
        decode_access_token(forged, SECRET)
    with pytest.raises(TokenError):
        decode_access_token(token, "another-secret-with-enough-length-9876")


def test_garbage_and_missing_claims_rejected() -> None:
    with pytest.raises(TokenError):
        decode_access_token("not-a-token", SECRET)
    now = datetime.now(UTC)
    no_ver = jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(minutes=1)},
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(TokenError):
        decode_access_token(no_ver, SECRET)
    none_alg = jwt.encode({"sub": "x"}, None, algorithm="none")
    with pytest.raises(TokenError):
        decode_access_token(none_alg, SECRET)


def test_token_version_mismatch_is_detectable() -> None:
    token = create_access_token(uuid.uuid4(), 1, SECRET, ttl_minutes=5)
    claims = decode_access_token(token, SECRET)
    current_version = 2  # user's token_version was bumped after issuance
    assert claims.token_version != current_version
