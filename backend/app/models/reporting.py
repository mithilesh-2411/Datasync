"""Report metadata model."""

from __future__ import annotations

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

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, ascii_char
from app.models.mixins import TimestampMixin


class Report(TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_reports_storage_key"),
        CheckConstraint("format IN ('xlsx', 'csv', 'pdf')", name="ck_reports_format"),
        CheckConstraint("status IN ('ready', 'failed')", name="ck_reports_status"),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0", name="ck_reports_file_size"
        ),
        CheckConstraint(
            "row_limit_applied IS NULL OR row_limit_applied > 0", name="ck_reports_row_limit"
        ),
        CheckConstraint(
            "(status = 'ready' AND storage_key IS NOT NULL AND file_size_bytes IS NOT NULL "
            "AND file_sha256 IS NOT NULL AND error_message IS NULL) "
            "OR (status = 'failed' AND storage_key IS NULL AND file_size_bytes IS NULL "
            "AND file_sha256 IS NULL AND row_limit_applied IS NULL "
            "AND error_message IS NOT NULL)",
            name="ck_reports_ready_consistency",
        ),
        Index("ix_reports_org_created", "organization_id", "created_at", "id"),
        Index("ix_reports_job", "job_id", "created_at"),
        Index("ix_reports_generator", "generated_by_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_reports_organization_id"),
        nullable=False,
    )
    job_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_jobs.id", ondelete="RESTRICT", name="fk_reports_job_id"),
        nullable=False,
    )
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ready", server_default=text("'ready'")
    )
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    download_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(ascii_char(64), nullable=True)
    row_limit_applied: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    generated_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_reports_generated_by_id"),
        nullable=False,
    )

    organization: Mapped[Organization] = relationship(back_populates="reports")
    job: Mapped[ReconciliationJob] = relationship(back_populates="reports")
    generator: Mapped[User] = relationship(back_populates="generated_reports", foreign_keys=[generated_by_id])
