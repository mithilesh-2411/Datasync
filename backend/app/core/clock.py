"""UTC clock abstraction for deterministic time handling and tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    """Callable returning the current naive UTC ``datetime``."""

    def __call__(self) -> datetime: ...


def utcnow() -> datetime:
    """Return the current UTC time as a naive ``datetime`` (MySQL DATETIME(6))."""

    return datetime.now(timezone.utc).replace(tzinfo=None)


def ensure_naive_utc(value: datetime) -> datetime:
    """Normalize a ``datetime`` to naive UTC."""

    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def format_utc_iso(value: datetime) -> str:
    """Format a UTC timestamp per API blueprint §1.

    Omits fractional seconds when zero; otherwise keeps microsecond precision
    with trailing ``Z`` (for example ``2026-12-24T10:15:00Z`` or
    ``2026-12-24T10:15:00.123456Z``).
    """

    naive = ensure_naive_utc(value)
    if naive.microsecond == 0:
        return naive.strftime("%Y-%m-%dT%H:%M:%SZ")
    return naive.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class FixedClock:
    """Deterministic clock helper for tests and simulations."""

    def __init__(self, initial: datetime) -> None:
        self._now = ensure_naive_utc(initial)

    def __call__(self) -> datetime:
        return self._now

    def advance(self, **kwargs: float) -> datetime:
        self._now = self._now + timedelta(**kwargs)
        return self._now

    def set(self, value: datetime) -> None:
        self._now = ensure_naive_utc(value)
