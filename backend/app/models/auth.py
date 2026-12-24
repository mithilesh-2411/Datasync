"""Authentication support tables: revoked tokens and rate-limit counters."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.db.types import MYSQL_TABLE_OPTIONS, ascii_char, datetime6
from app.models.mixins import TimestampMixin


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    __table_args__ = (
        Index("ix_revoked_tokens_expires", "expires_at"),
        # InnoDB needs an index on the FK column; naming it explicitly keeps
        # Alembic autogenerate deterministic.
        Index("ix_revoked_tokens_user", "user_id"),
        MYSQL_TABLE_OPTIONS,
    )

    jti: Mapped[str] = mapped_column(ascii_char(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE", name="fk_revoked_tokens_user_id"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(datetime6(), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(
        datetime6(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP(6)"),
    )

    user: Mapped[User] = relationship(back_populates="revoked_tokens")


class RateLimitCounter(TimestampMixin, Base):
    __tablename__ = "rate_limit_counters"
    __table_args__ = (
        UniqueConstraint("key_hash", "bucket", "window_start", name="uq_rate_limits_key"),
        CheckConstraint("attempt_count >= 0", name="ck_rate_limits_attempt_count"),
        Index("ix_rate_limits_window", "window_start"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(ascii_char(64), nullable=False)
    bucket: Mapped[str] = mapped_column(String(40), nullable=False)
    window_start: Mapped[datetime] = mapped_column(datetime6(), nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
