"""Shared SQLAlchemy declarative base, naming conventions, and UTC helper."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic names for implicitly generated constraints and indexes. Every
# constraint in this project is also named explicitly in ``__table_args__`` so
# the generated MySQL DDL matches the Phase 1 data-model contract exactly.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by every ORM model."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
    """Return the current UTC time as a naive ``datetime`` for MySQL DATETIME.

    All database timestamps are stored as UTC in ``DATETIME(6)`` columns.
    MySQL ``DATETIME`` has no time-zone component, so application code passes
    naive UTC values deliberately and formats/parses ISO-8601 with a trailing
    ``Z`` at API boundaries.
    """

    return datetime.now(timezone.utc).replace(tzinfo=None)
