"""Security primitives tests: password policy, Argon2id, JWT, CSRF, HMAC."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.clock import FixedClock
from app.core.errors import AuthenticationError, ErrorCode
from app.core.security import (
    JWT_ALGORITHM,
    create_access_token,
    create_csrf_token,
    decode_access_token,
    hash_password,
    hmac_sha256_hex,
    password_needs_rehash,
    validate_password_policy,
    verify_csrf_token,
    verify_dummy_password,
    verify_password,
)

SECRET = "s3cr3t-K3y-f0r-S3cur1ty-Unit-T3sts-2026!"
ISSUER = "datasync-enterprise"
AUDIENCE = "datasync-api"


def test_password_policy_accepts_strong_and_rejects_weak_without_echoing() -> None:
    assert validate_password_policy("StrongPass!234") == []

    weak = "short"
    errors = validate_password_policy(weak)
    assert len(errors) >= 3
    assert all(weak not in err for err in errors)

    assert validate_password_policy("a" * 129 + "A1!")
    assert validate_password_policy("alllowercase1!")
    assert validate_password_policy("ALLUPPERCASE1!")
    assert validate_password_policy("NoDigitsHere!!")
    assert validate_password_policy("NoSpecial12345")


def test_argon2id_hash_verify_and_dummy() -> None:
    hashed = hash_password("StrongPass!234")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass!234", hashed) is True
    assert verify_password("WrongPass!234", hashed) is False
    assert verify_password("StrongPass!234", "not-a-valid-hash") is False
    assert verify_password("StrongPass!234", "") is False
    assert password_needs_rehash(hashed) is False
    assert password_needs_rehash("corrupt") is True
    # Dummy check must run without raising and never authenticate.
    verify_dummy_password("anything")


def test_jwt_create_decode_and_failure_codes() -> None:
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    clock = FixedClock(now_utc)
    token, claims = create_access_token(
        user_id=42,
        token_version=3,
        secret_key=SECRET,
        issuer=ISSUER,
        audience=AUDIENCE,
        expires_minutes=30,
        clock=clock,
    )
    decoded = decode_access_token(token, secret_key=SECRET, issuer=ISSUER, audience=AUDIENCE)
    assert decoded == claims
    assert decoded.user_id == 42
    assert decoded.token_version == 3
    assert decoded.expires_at == now_utc + timedelta(minutes=30)

    # Expired token
    past_epoch = int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp())
    expired = jwt.encode(
        {
            "sub": "42",
            "jti": claims.jti,
            "tv": 3,
            "iat": past_epoch - 600,
            "exp": past_epoch,
            "iss": ISSUER,
            "aud": AUDIENCE,
        },
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AuthenticationError) as exc_exp:
        decode_access_token(expired, secret_key=SECRET, issuer=ISSUER, audience=AUDIENCE)
    assert exc_exp.value.code == ErrorCode.TOKEN_EXPIRED

    # Tampered signature / wrong secret / wrong issuer / wrong audience
    with pytest.raises(AuthenticationError) as exc_sig:
        decode_access_token(token + "x", secret_key=SECRET, issuer=ISSUER, audience=AUDIENCE)
    assert exc_sig.value.code == ErrorCode.TOKEN_INVALID

    with pytest.raises(AuthenticationError) as exc_iss:
        decode_access_token(token, secret_key=SECRET, issuer="other-issuer", audience=AUDIENCE)
    assert exc_iss.value.code == ErrorCode.TOKEN_INVALID

    with pytest.raises(AuthenticationError) as exc_aud:
        decode_access_token(token, secret_key=SECRET, issuer=ISSUER, audience="other-audience")
    assert exc_aud.value.code == ErrorCode.TOKEN_INVALID

    # Missing required claim (tv)
    now_epoch = int(datetime.now(timezone.utc).timestamp())
    missing_tv = jwt.encode(
        {
            "sub": "42",
            "jti": claims.jti,
            "iat": now_epoch,
            "exp": now_epoch + 600,
            "iss": ISSUER,
            "aud": AUDIENCE,
        },
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AuthenticationError) as exc_claim:
        decode_access_token(missing_tv, secret_key=SECRET, issuer=ISSUER, audience=AUDIENCE)
    assert exc_claim.value.code == ErrorCode.TOKEN_INVALID


def test_csrf_token_is_bound_to_jti_and_rejects_mismatches() -> None:
    jti_a = "11111111-1111-4111-8111-111111111111"
    jti_b = "22222222-2222-4222-8222-222222222222"
    csrf = create_csrf_token(jti=jti_a, secret_key=SECRET)

    assert verify_csrf_token(cookie_token=csrf, header_token=csrf, jti=jti_a, secret_key=SECRET)
    assert not verify_csrf_token(cookie_token=csrf, header_token=csrf, jti=jti_b, secret_key=SECRET)
    assert not verify_csrf_token(cookie_token=csrf, header_token=csrf + "0", jti=jti_a, secret_key=SECRET)
    assert not verify_csrf_token(cookie_token=csrf, header_token=None, jti=jti_a, secret_key=SECRET)
    assert not verify_csrf_token(cookie_token=None, header_token=csrf, jti=jti_a, secret_key=SECRET)
    assert not verify_csrf_token(cookie_token="malformed", header_token="malformed", jti=jti_a, secret_key=SECRET)


def test_hmac_sha256_hex_is_deterministic_and_namespaced() -> None:
    h1 = hmac_sha256_hex("127.0.0.1", secret_key=SECRET, namespace="rl:login_ip")
    h2 = hmac_sha256_hex("127.0.0.1", secret_key=SECRET, namespace="rl:login_ip")
    h3 = hmac_sha256_hex("127.0.0.1", secret_key=SECRET, namespace="rl:register_ip")
    assert h1 == h2
    assert h1 != h3
    assert len(h1) == 64
    assert h1 == h1.lower()
