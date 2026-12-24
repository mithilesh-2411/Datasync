"""Reusable mapped-column mixins."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import utcnow
from app.db.types import datetime6


class CreatedAtMixin:
    """Immutable tables carry only ``created_at``."""

    created_at: Mapped[datetime] = mapped_column(
        datetime6(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP(6)"),
    )


class TimestampMixin(CreatedAtMixin):
    """Mutable tables carry ``created_at`` and ORM-managed ``updated_at``."""

    updated_at: Mapped[datetime] = mapped_column(
        datetime6(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=text("CURRENT_TIMESTAMP(6)"),
    )
