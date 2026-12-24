"""Notification delivery log model."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, datetime6
from app.models.mixins import CreatedAtMixin


class NotificationLog(CreatedAtMixin, Base):
    __tablename__ = "notification_logs"
    __table_args__ = (
        CheckConstraint("channel IN ('email')", name="ck_notifications_channel"),
        CheckConstraint(
            "status IN ('queued', 'sent', 'failed', 'skipped')",
            name="ck_notifications_status",
        ),
        Index("ix_notifications_org_created", "organization_id", "created_at"),
        Index("ix_notifications_status_created", "status", "created_at"),
        Index("ix_notifications_user", "user_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="SET NULL", name="fk_notification_logs_organization_id"),
        nullable=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", name="fk_notification_logs_user_id"),
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(
        String(20), nullable=False, default="email", server_default=text("'email'")
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    template: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued", server_default=text("'queued'")
    )
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)

    organization: Mapped[Organization | None] = relationship(back_populates="notification_logs")
    user: Mapped[User | None] = relationship(back_populates="notification_logs", foreign_keys=[user_id])
