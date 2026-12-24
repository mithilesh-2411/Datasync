"""Exception management models: exceptions, comments, and history."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, datetime6
from app.models.mixins import CreatedAtMixin, TimestampMixin


class ExceptionRecord(TimestampMixin, Base):
    __tablename__ = "exceptions"
    __table_args__ = (
        UniqueConstraint("result_id", name="uq_exceptions_result"),
        CheckConstraint(
            "category IN ('field_mismatch', 'missing_in_a', 'missing_in_b', "
            "'duplicate_key', 'invalid_data', 'unprocessed')",
            name="ck_exceptions_category",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'resolved', 'reopened', 'closed')",
            name="ck_exceptions_status",
        ),
        Index("ix_exceptions_org_status", "organization_id", "status", "updated_at"),
        Index("ix_exceptions_org_assignee", "organization_id", "assignee_id", "status"),
        Index("ix_exceptions_org_category", "organization_id", "category"),
        Index("ix_exceptions_org_created", "organization_id", "created_at"),
        Index("ix_exceptions_job", "job_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_exceptions_organization_id"),
        nullable=False,
    )
    job_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_jobs.id", ondelete="RESTRICT", name="fk_exceptions_job_id"),
        nullable=False,
    )
    result_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_results.id", ondelete="CASCADE", name="fk_exceptions_result_id"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default=text("'open'")
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", name="fk_exceptions_assignee_id"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)

    organization: Mapped[Organization] = relationship(
        back_populates="exceptions", foreign_keys=[organization_id]
    )
    job: Mapped[ReconciliationJob] = relationship(back_populates="exceptions")
    result: Mapped[ReconciliationResult] = relationship(back_populates="exception_record")
    assignee: Mapped[User | None] = relationship(
        back_populates="assigned_exceptions", foreign_keys=[assignee_id]
    )
    comments: Mapped[list[ExceptionComment]] = relationship(
        back_populates="exception_record",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ExceptionComment.id",
    )
    history: Mapped[list[ExceptionHistory]] = relationship(
        back_populates="exception_record",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ExceptionHistory.id",
    )


class ExceptionComment(TimestampMixin, Base):
    __tablename__ = "exception_comments"
    __table_args__ = (
        Index("ix_exception_comments_exception", "exception_id", "created_at", "id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_exception_comments_organization_id"),
        nullable=False,
    )
    exception_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("exceptions.id", ondelete="CASCADE", name="fk_exception_comments_exception_id"),
        nullable=False,
    )
    author_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_exception_comments_author_id"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="exception_comments")
    exception_record: Mapped[ExceptionRecord] = relationship(back_populates="comments")
    author: Mapped[User] = relationship(back_populates="exception_comments", foreign_keys=[author_id])


class ExceptionHistory(CreatedAtMixin, Base):
    __tablename__ = "exception_history"
    __table_args__ = (
        CheckConstraint(
            "action IN ('created', 'assigned', 'unassigned', 'status_changed', 'commented')",
            name="ck_exception_history_action",
        ),
        Index("ix_exception_history_exception", "exception_id", "created_at", "id"),
        Index("ix_exception_history_org", "organization_id", "created_at"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_exception_history_organization_id"),
        nullable=False,
    )
    exception_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("exceptions.id", ondelete="CASCADE", name="fk_exception_history_exception_id"),
        nullable=False,
    )
    actor_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", name="fk_exception_history_actor_id"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    from_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    to_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="exception_history_entries")
    exception_record: Mapped[ExceptionRecord] = relationship(back_populates="history")
    actor: Mapped[User | None] = relationship(
        back_populates="exception_history_events", foreign_keys=[actor_id]
    )
