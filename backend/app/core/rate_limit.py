"""Database-backed fixed-window rate limiter (SEC-06).

Counters live in ``rate_limit_counters`` keyed by HMAC-SHA256 hex hashes of the
limit identifier, so raw IPs and emails are never persisted in the limiter table.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.clock import Clock, ensure_naive_utc, utcnow
from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.core.security import hmac_sha256_hex
from app.models.auth import RateLimitCounter


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    """Definition of a fixed-window rate limit."""

    bucket: str
    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    """Outcome of a rate-limit check-and-increment operation."""

    allowed: bool
    bucket: str
    limit: int
    current_count: int
    remaining: int
    window_start: datetime
    retry_after_seconds: int


def build_default_rules(settings: Settings) -> dict[str, RateLimitRule]:
    """Build the SEC-06 rate-limit rule registry from application settings."""

    return {
        "login_email": RateLimitRule(
            bucket="login_email",
            limit=settings.rate_limit_login_email_per_minute,
            window_seconds=60,
        ),
        "login_ip": RateLimitRule(
            bucket="login_ip",
            limit=settings.rate_limit_login_ip_per_minute,
            window_seconds=60,
        ),
        "register_ip": RateLimitRule(
            bucket="register_ip",
            limit=settings.rate_limit_register_per_hour,
            window_seconds=3600,
        ),
        "password_change": RateLimitRule(
            bucket="password_change",
            limit=settings.rate_limit_password_change_per_15_min,
            window_seconds=900,
        ),
        "upload_user": RateLimitRule(
            bucket="upload_user",
            limit=settings.rate_limit_upload_per_hour,
            window_seconds=3600,
        ),
        "reconciliation_user": RateLimitRule(
            bucket="reconciliation_user",
            limit=settings.rate_limit_reconciliation_per_hour,
            window_seconds=3600,
        ),
        "report_user": RateLimitRule(
            bucket="report_user",
            limit=settings.rate_limit_report_per_hour,
            window_seconds=3600,
        ),
    }


def align_window_start(now: datetime, window_seconds: int) -> datetime:
    """Align a UTC timestamp down to the start of its fixed window."""

    if window_seconds <= 0:
        raise ValueError("window_seconds must be positive.")
    naive = ensure_naive_utc(now)
    epoch_seconds = int(naive.replace(tzinfo=timezone.utc).timestamp())
    aligned = (epoch_seconds // window_seconds) * window_seconds
    return datetime.fromtimestamp(aligned, tz=timezone.utc).replace(tzinfo=None)


def compute_retry_after_seconds(
    now: datetime,
    window_start: datetime,
    window_seconds: int,
) -> int:
    """Return the ceiling seconds remaining until the current window resets."""

    window_end = window_start + timedelta(seconds=window_seconds)
    remaining = (window_end - ensure_naive_utc(now)).total_seconds()
    return max(1, int(math.ceil(remaining)))


def hash_rate_limit_key(identifier: str, *, bucket: str, secret_key: str) -> str:
    """Return the HMAC-SHA256 hex digest for a rate-limit identifier."""

    normalized = identifier.strip().lower()
    return hmac_sha256_hex(normalized, secret_key=secret_key, namespace=f"rl:{bucket}")


class RateLimiter:
    """Atomic fixed-window rate limiter backed by MySQL ``rate_limit_counters``."""

    def __init__(self, *, secret_key: str, clock: Clock = utcnow) -> None:
        self._secret_key = secret_key
        self._clock = clock

    def check_and_increment(
        self,
        db: Session,
        *,
        rule: RateLimitRule,
        identifier: str,
    ) -> RateLimitResult:
        """Atomically increment the counter for ``(identifier, rule)`` and return status."""

        now = ensure_naive_utc(self._clock())
        window_start = align_window_start(now, rule.window_seconds)
        key_hash = hash_rate_limit_key(
            identifier,
            bucket=rule.bucket,
            secret_key=self._secret_key,
        )

        stmt = mysql_insert(RateLimitCounter).values(
            key_hash=key_hash,
            bucket=rule.bucket,
            window_start=window_start,
            attempt_count=1,
            created_at=now,
            updated_at=now,
        )
        upsert_stmt = stmt.on_duplicate_key_update(
            attempt_count=RateLimitCounter.attempt_count + 1,
            updated_at=now,
        )
        db.execute(upsert_stmt)

        count_stmt = select(RateLimitCounter.attempt_count).where(
            RateLimitCounter.key_hash == key_hash,
            RateLimitCounter.bucket == rule.bucket,
            RateLimitCounter.window_start == window_start,
        )
        current_count = int(db.execute(count_stmt).scalar_one())
        allowed = current_count <= rule.limit
        remaining = max(0, rule.limit - current_count)
        retry_after = (
            0
            if allowed
            else compute_retry_after_seconds(now, window_start, rule.window_seconds)
        )
        return RateLimitResult(
            allowed=allowed,
            bucket=rule.bucket,
            limit=rule.limit,
            current_count=current_count,
            remaining=remaining,
            window_start=window_start,
            retry_after_seconds=retry_after,
        )

    def enforce(
        self,
        db: Session,
        *,
        rule: RateLimitRule,
        identifier: str,
        message: str = "Too many requests. Please try again later.",
    ) -> RateLimitResult:
        """Increment and raise ``RateLimitedError`` (HTTP 429) if over limit."""

        result = self.check_and_increment(db, rule=rule, identifier=identifier)
        if not result.allowed:
            raise RateLimitedError(message, retry_after_seconds=result.retry_after_seconds)
        return result
