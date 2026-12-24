"""Cryptographic and security primitives for DataSync Enterprise.

Implements:
- Password policy validation (AUTH-04: 12–128 chars, upper, lower, digit, special).
- Argon2id password hashing/verification + dummy verification for unknown emails.
- HS256 JWT creation/decoding with strict claim checks (sub, jti, tv, iat, exp, iss, aud).
- Signed double-submit CSRF tokens bound to JWT ``jti``.
- Deterministic HMAC-SHA256 hex hashing for rate-limit keys.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.core.clock import Clock, utcnow
from app.core.errors import AuthenticationError, ErrorCode

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

JWT_ALGORITHM = "HS256"
REQUIRED_JWT_CLAIMS = ("sub", "jti", "tv", "iat", "exp", "iss", "aud")

_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

# Precomputed once at module import so unknown-email logins perform a real
# Argon2id verification without revealing account existence via timing.
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from an access JWT."""

    user_id: int
    jti: str
    token_version: int
    issued_at: datetime
    expires_at: datetime
    issuer: str
    audience: str


def constant_time_equals(left: str, right: str) -> bool:
    """Compare two strings in constant time."""

    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def validate_password_policy(password: str) -> list[str]:
    """Return a list of policy failure messages without echoing the password."""

    errors: list[str] = []
    if len(password) < PASSWORD_MIN_LENGTH:
        errors.append(f"Password must be at least {PASSWORD_MIN_LENGTH} characters long.")
    if len(password) > PASSWORD_MAX_LENGTH:
        errors.append(f"Password must be at most {PASSWORD_MAX_LENGTH} characters long.")
    if not any(ch.isupper() for ch in password):
        errors.append("Password must contain at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        errors.append("Password must contain at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        errors.append("Password must contain at least one digit.")
    if not any(not ch.isalnum() and not ch.isspace() for ch in password):
        errors.append("Password must contain at least one special character.")
    return errors


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""

    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""

    if not password_hash:
        return False
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True when stored Argon2id parameters differ from current defaults."""

    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def verify_dummy_password(password: str) -> None:
    """Perform a full Argon2id verification against a dummy hash (always False)."""

    verify_password(password, _DUMMY_PASSWORD_HASH)


def create_access_token(
    *,
    user_id: int,
    token_version: int,
    secret_key: str,
    issuer: str,
    audience: str,
    expires_minutes: int = 30,
    jti: str | None = None,
    clock: Clock = utcnow,
) -> tuple[str, AccessTokenClaims]:
    """Sign and return a short-lived HS256 JWT along with its claims."""

    if user_id <= 0:
        raise ValueError("user_id must be a positive integer.")
    if token_version < 0:
        raise ValueError("token_version must be non-negative.")
    if not secret_key:
        raise ValueError("secret_key is required.")
    if expires_minutes <= 0:
        raise ValueError("expires_minutes must be positive.")

    token_jti = jti or str(uuid.uuid4())
    issued_naive = clock().replace(microsecond=0)
    expires_naive = issued_naive + timedelta(minutes=expires_minutes)
    iat_epoch = int(issued_naive.replace(tzinfo=timezone.utc).timestamp())
    exp_epoch = int(expires_naive.replace(tzinfo=timezone.utc).timestamp())

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": token_jti,
        "tv": token_version,
        "iat": iat_epoch,
        "exp": exp_epoch,
        "iss": issuer,
        "aud": audience,
    }
    encoded = jwt.encode(payload, secret_key, algorithm=JWT_ALGORITHM)
    claims = AccessTokenClaims(
        user_id=user_id,
        jti=token_jti,
        token_version=token_version,
        issued_at=issued_naive,
        expires_at=expires_naive,
        issuer=issuer,
        audience=audience,
    )
    return encoded, claims


def decode_access_token(
    token: str,
    *,
    secret_key: str,
    issuer: str,
    audience: str,
) -> AccessTokenClaims:
    """Decode and validate an access JWT, raising ``AuthenticationError`` on failure."""

    if not token or not token.strip():
        raise AuthenticationError(
            "Authentication token is invalid.",
            code=ErrorCode.TOKEN_INVALID,
        )

    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[JWT_ALGORITHM],
            issuer=issuer,
            audience=audience,
            options={"require": list(REQUIRED_JWT_CLAIMS)},
        )
    except ExpiredSignatureError as exc:
        raise AuthenticationError(
            "Authentication token has expired.",
            code=ErrorCode.TOKEN_EXPIRED,
        ) from exc
    except InvalidTokenError as exc:
        raise AuthenticationError(
            "Authentication token is invalid.",
            code=ErrorCode.TOKEN_INVALID,
        ) from exc

    try:
        sub_raw = payload["sub"]
        if not isinstance(sub_raw, str) or not sub_raw.isdigit():
            raise ValueError("sub must be a numeric string")
        user_id = int(sub_raw)
        if user_id <= 0:
            raise ValueError("sub must be positive")

        jti = payload["jti"]
        if not isinstance(jti, str):
            raise ValueError("jti must be a string")
        # Validate canonical UUID shape.
        uuid.UUID(jti)

        tv = payload["tv"]
        if isinstance(tv, bool) or not isinstance(tv, int) or tv < 0:
            raise ValueError("tv must be a non-negative integer")

        iat_val = int(payload["iat"])
        exp_val = int(payload["exp"])
        issued_at = datetime.fromtimestamp(iat_val, tz=timezone.utc).replace(tzinfo=None)
        expires_at = datetime.fromtimestamp(exp_val, tz=timezone.utc).replace(tzinfo=None)
        iss = str(payload["iss"])
        aud = str(payload["aud"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthenticationError(
            "Authentication token is invalid.",
            code=ErrorCode.TOKEN_INVALID,
        ) from exc

    return AccessTokenClaims(
        user_id=user_id,
        jti=jti,
        token_version=tv,
        issued_at=issued_at,
        expires_at=expires_at,
        issuer=iss,
        audience=aud,
    )


def hmac_sha256_hex(value: str, *, secret_key: str, namespace: str = "") -> str:
    """Compute a deterministic HMAC-SHA256 hex digest (64 lowercase ASCII chars)."""

    if not secret_key:
        raise ValueError("secret_key is required.")
    message = f"{namespace}:{value}" if namespace else value
    return hmac.new(
        secret_key.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_csrf_token(*, jti: str, secret_key: str, nonce: str | None = None) -> str:
    """Create a signed double-submit CSRF token bound to the JWT ``jti``."""

    if not jti:
        raise ValueError("jti is required to bind a CSRF token.")
    token_nonce = nonce if nonce is not None else secrets.token_hex(32)
    signature = hmac_sha256_hex(f"{token_nonce}:{jti}", secret_key=secret_key, namespace="csrf")
    return f"{token_nonce}.{signature}"


def verify_csrf_token(
    *,
    cookie_token: str | None,
    header_token: str | None,
    jti: str,
    secret_key: str,
) -> bool:
    """Verify the signed double-submit CSRF cookie and header against the JWT ``jti``."""

    if not cookie_token or not header_token or not jti:
        return False
    if not constant_time_equals(cookie_token, header_token):
        return False
    if "." not in cookie_token:
        return False
    nonce, provided_sig = cookie_token.split(".", 1)
    if not nonce or not provided_sig:
        return False
    expected_sig = hmac_sha256_hex(f"{nonce}:{jti}", secret_key=secret_key, namespace="csrf")
    return constant_time_equals(provided_sig, expected_sig)
