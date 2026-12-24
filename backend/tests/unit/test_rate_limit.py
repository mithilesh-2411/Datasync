"""Rate limiter unit tests (window alignment, HMAC keys, retry-after, upsert logic)."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.errors import ErrorCode, RateLimitedError
from app.core.rate_limit import (
    RateLimiter,
    RateLimitRule,
    align_window_start,
    build_default_rules,
    compute_retry_after_seconds,
    hash_rate_limit_key,
)

SECRET = "rate-limit-unit-test-secret-key-at-least-32-bytes"


def test_window_alignment_and_retry_after() -> None:
    now = datetime(2026, 12, 24, 10, 15, 42, 500_000)
    assert align_window_start(now, 60) == datetime(2026, 12, 24, 10, 15, 0)
    assert align_window_start(now, 3600) == datetime(2026, 12, 24, 10, 0, 0)
    assert compute_retry_after_seconds(now, datetime(2026, 12, 24, 10, 15, 0), 60) == 18

    at_end = datetime(2026, 12, 24, 10, 16, 0)
    assert compute_retry_after_seconds(at_end, datetime(2026, 12, 24, 10, 15, 0), 60) == 1


def test_default_rules_match_sec06() -> None:
    settings = Settings(
        _env_file=None,
        secret_key=SECRET,
        database_url="mysql+pymysql://u:p@127.0.0.1:3306/db",
    )
    rules = build_default_rules(settings)
    assert rules["login_email"].limit == 5 and rules["login_email"].window_seconds == 60
    assert rules["login_ip"].limit == 30 and rules["login_ip"].window_seconds == 60
    assert rules["register_ip"].limit == 5 and rules["register_ip"].window_seconds == 3600
    assert rules["password_change"].limit == 5 and rules["password_change"].window_seconds == 900
    assert rules["upload_user"].limit == 30 and rules["upload_user"].window_seconds == 3600
    assert rules["reconciliation_user"].limit == 30 and rules["reconciliation_user"].window_seconds == 3600
    assert rules["report_user"].limit == 60 and rules["report_user"].window_seconds == 3600


def test_key_hashing_normalizes_and_separates_buckets() -> None:
    k1 = hash_rate_limit_key(" User@Example.com ", bucket="login_email", secret_key=SECRET)
    k2 = hash_rate_limit_key("user@example.com", bucket="login_email", secret_key=SECRET)
    k3 = hash_rate_limit_key("user@example.com", bucket="login_ip", secret_key=SECRET)
    assert k1 == k2
    assert k1 != k3
    assert len(k1) == 64


def test_rate_limiter_enforces_limit_with_retry_after() -> None:
    clock = FixedClock(datetime(2026, 12, 24, 10, 15, 20))
    limiter = RateLimiter(secret_key=SECRET, clock=clock)
    rule = RateLimitRule(bucket="login_email", limit=2, window_seconds=60)

    counts = iter([1, 2, 3])
    fake_db = MagicMock()

    def execute_side_effect(stmt):
        result = MagicMock()
        if stmt.__class__.__name__ == "Select":
            result.scalar_one.return_value = next(counts)
        return result

    fake_db.execute.side_effect = execute_side_effect

    r1 = limiter.enforce(fake_db, rule=rule, identifier="127.0.0.1:a@b.test")
    assert r1.allowed is True and r1.remaining == 1

    r2 = limiter.enforce(fake_db, rule=rule, identifier="127.0.0.1:a@b.test")
    assert r2.allowed is True and r2.remaining == 0

    with pytest.raises(RateLimitedError) as exc_info:
        limiter.enforce(fake_db, rule=rule, identifier="127.0.0.1:a@b.test")
    assert exc_info.value.code == ErrorCode.RATE_LIMITED
    assert exc_info.value.status_code == 429
    assert exc_info.value.headers["Retry-After"] == "40"
