"""Reconciliation job, attempt history, result, and detail models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT, TINYINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, ascii_char, datetime6
from app.models.mixins import CreatedAtMixin, TimestampMixin

_SCENARIO_CHECK = "scenario IN ('employee', 'financial', 'inventory', 'customer', 'custom')"


class ReconciliationJob(TimestampMixin, Base):
    __tablename__ = "reconciliation_jobs"
    __table_args__ = (
        CheckConstraint(_SCENARIO_CHECK, name="ck_reconciliation_jobs_scenario"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_reconciliation_jobs_status",
        ),
        CheckConstraint("dataset_a_id <> dataset_b_id", name="ck_jobs_distinct_datasets"),
        CheckConstraint(
            "attempt_count BETWEEN 0 AND 4", name="ck_reconciliation_jobs_attempt_count"
        ),
        CheckConstraint(
            "retry_count BETWEEN 0 AND 3", name="ck_reconciliation_jobs_retry_count"
        ),
        CheckConstraint(
            "(attempt_count = retry_count) OR (attempt_count = retry_count + 1)",
            name="ck_jobs_retry_accounting",
        ),
        CheckConstraint(
            "(status = 'queued' AND next_attempt_at IS NOT NULL) "
            "OR (status <> 'queued' AND next_attempt_at IS NULL)",
            name="ck_jobs_next_attempt",
        ),
        CheckConstraint(
            "matched_count >= 0 AND mismatched_count >= 0 AND missing_in_a_count >= 0 "
            "AND missing_in_b_count >= 0 AND duplicate_count >= 0 AND invalid_count >= 0 "
            "AND unprocessed_count >= 0 AND (rows_a IS NULL OR rows_a >= 0) "
            "AND (rows_b IS NULL OR rows_b >= 0) "
            "AND (result_count IS NULL OR result_count >= 0)",
            name="ck_jobs_counts",
        ),
        CheckConstraint(
            "success_rate IS NULL OR (success_rate >= 0 AND success_rate <= 100)",
            name="ck_jobs_success_rate",
        ),
        Index("ix_jobs_org_created", "organization_id", "created_at", "id"),
        Index("ix_jobs_org_status", "organization_id", "status"),
        Index("ix_jobs_org_scenario_completed", "organization_id", "scenario", "completed_at"),
        Index("ix_jobs_queue", "status", "next_attempt_at", "id"),
        Index("ix_jobs_stale", "status", "heartbeat_at"),
        Index("ix_jobs_dataset_a", "dataset_a_id"),
        Index("ix_jobs_dataset_b", "dataset_b_id"),
        Index("ix_jobs_mapping", "mapping_id"),
        Index("ix_jobs_created_by", "created_by_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_reconciliation_jobs_organization_id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    scenario: Mapped[str] = mapped_column(String(30), nullable=False)
    dataset_a_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("datasets.id", ondelete="RESTRICT", name="fk_reconciliation_jobs_dataset_a_id"),
        nullable=False,
    )
    dataset_b_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("datasets.id", ondelete="RESTRICT", name="fk_reconciliation_jobs_dataset_b_id"),
        nullable=False,
    )
    mapping_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("column_mappings.id", ondelete="SET NULL", name="fk_reconciliation_jobs_mapping_id"),
        nullable=True,
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_reconciliation_jobs_created_by_id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued", server_default=text("'queued'")
    )
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), nullable=False)
    dataset_a_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), nullable=False)
    dataset_b_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        TINYINT(), nullable=False, default=0, server_default=text("0")
    )
    retry_count: Mapped[int] = mapped_column(
        TINYINT(), nullable=False, default=0, server_default=text("0")
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    rows_a: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rows_b: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    matched_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    mismatched_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    missing_in_a_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    missing_in_b_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    duplicate_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    invalid_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    unprocessed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    success_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="reconciliation_jobs")
    dataset_a: Mapped[Dataset] = relationship(
        back_populates="jobs_as_dataset_a", foreign_keys=[dataset_a_id]
    )
    dataset_b: Mapped[Dataset] = relationship(
        back_populates="jobs_as_dataset_b", foreign_keys=[dataset_b_id]
    )
    mapping: Mapped[ColumnMapping | None] = relationship(
        back_populates="jobs", foreign_keys=[mapping_id]
    )
    creator: Mapped[User] = relationship(back_populates="created_jobs", foreign_keys=[created_by_id])
    attempts: Mapped[list[ReconciliationAttempt]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReconciliationAttempt.attempt_number",
    )
    results: Mapped[list[ReconciliationResult]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReconciliationResult.id",
    )
    exceptions: Mapped[list[ExceptionRecord]] = relationship(back_populates="job", passive_deletes=True)
    reports: Mapped[list[Report]] = relationship(back_populates="job", passive_deletes=True)


class ReconciliationAttempt(TimestampMixin, Base):
    __tablename__ = "reconciliation_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_number", name="uq_attempts_job_number"),
        CheckConstraint("attempt_number BETWEEN 1 AND 4", name="ck_attempts_number"),
        CheckConstraint(
            "status IN ('running', 'completed', 'failed_transient', 'failed_permanent')",
            name="ck_attempts_status",
        ),
        CheckConstraint("heartbeat_at >= started_at", name="ck_attempts_heartbeat"),
        CheckConstraint(
            "status <> 'running' OR (finished_at IS NULL AND failure_reason_code IS NULL "
            "AND failure_message IS NULL AND retry_delay_seconds IS NULL "
            "AND next_attempt_at IS NULL)",
            name="ck_attempts_running_consistency",
        ),
        CheckConstraint(
            "status <> 'completed' OR (finished_at IS NOT NULL AND finished_at >= started_at "
            "AND failure_reason_code IS NULL AND failure_message IS NULL "
            "AND retry_delay_seconds IS NULL AND next_attempt_at IS NULL)",
            name="ck_attempts_completed_consistency",
        ),
        CheckConstraint(
            "status <> 'failed_transient' OR (finished_at IS NOT NULL "
            "AND finished_at >= started_at AND failure_reason_code IS NOT NULL "
            "AND failure_message IS NOT NULL AND ((retry_delay_seconds IS NULL "
            "AND next_attempt_at IS NULL) OR (retry_delay_seconds IS NOT NULL "
            "AND retry_delay_seconds > 0 AND next_attempt_at IS NOT NULL "
            "AND next_attempt_at >= finished_at)))",
            name="ck_attempts_transient_consistency",
        ),
        CheckConstraint(
            "status <> 'failed_permanent' OR (finished_at IS NOT NULL "
            "AND finished_at >= started_at AND failure_reason_code IS NOT NULL "
            "AND failure_message IS NOT NULL AND retry_delay_seconds IS NULL "
            "AND next_attempt_at IS NULL)",
            name="ck_attempts_permanent_consistency",
        ),
        CheckConstraint(
            "(failure_reason_code IS NULL OR CHAR_LENGTH(TRIM(failure_reason_code)) > 0) "
            "AND (failure_message IS NULL OR CHAR_LENGTH(TRIM(failure_message)) > 0)",
            name="ck_attempts_failure_text",
        ),
        Index("ix_attempts_org_started", "organization_id", "started_at", "id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_reconciliation_attempts_organization_id"),
        nullable=False,
    )
    job_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_jobs.id", ondelete="CASCADE", name="fk_reconciliation_attempts_job_id"),
        nullable=False,
    )
    attempt_number: Mapped[int] = mapped_column(TINYINT(), nullable=False)
    worker_id: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="running", server_default=text("'running'")
    )
    started_at: Mapped[datetime] = mapped_column(datetime6(), nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column(datetime6(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)
    failure_reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    retry_delay_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="reconciliation_attempts")
    job: Mapped[ReconciliationJob] = relationship(back_populates="attempts")


class ReconciliationResult(CreatedAtMixin, Base):
    __tablename__ = "reconciliation_results"
    __table_args__ = (
        UniqueConstraint("job_id", "record_key_hash", name="uq_results_job_key_hash"),
        CheckConstraint(
            "classification IN ('matched', 'mismatched', 'missing_in_a', 'missing_in_b', "
            "'duplicate', 'invalid', 'unprocessed')",
            name="ck_results_classification",
        ),
        CheckConstraint("difference_count >= 0", name="ck_results_difference_count"),
        Index("ix_results_job_class", "job_id", "classification", "id"),
        Index("ix_results_org_class", "organization_id", "classification"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_reconciliation_results_organization_id"),
        nullable=False,
    )
    job_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_jobs.id", ondelete="CASCADE", name="fk_reconciliation_results_job_id"),
        nullable=False,
    )
    record_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    record_key_hash: Mapped[str | None] = mapped_column(ascii_char(64), nullable=True)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    difference_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    row_numbers_a: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    row_numbers_b: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="reconciliation_results")
    job: Mapped[ReconciliationJob] = relationship(back_populates="results")
    details: Mapped[list[ReconciliationDetail]] = relationship(
        back_populates="result",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReconciliationDetail.id",
    )
    exception_record: Mapped[ExceptionRecord | None] = relationship(
        back_populates="result", uselist=False, passive_deletes=True
    )


class ReconciliationDetail(CreatedAtMixin, Base):
    __tablename__ = "reconciliation_details"
    __table_args__ = (
        CheckConstraint(
            "detail_type IN ('value_mismatch', 'invalid_value', 'duplicate_key', "
            "'record_error', 'unprocessed')",
            name="ck_details_type",
        ),
        Index("ix_details_result", "result_id", "id"),
        Index("ix_details_org_type", "organization_id", "detail_type"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_reconciliation_details_organization_id"),
        nullable=False,
    )
    result_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reconciliation_results.id", ondelete="CASCADE", name="fk_reconciliation_details_result_id"),
        nullable=False,
    )
    field_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    detail_type: Mapped[str] = mapped_column(String(30), nullable=False)
    dataset_a_value: Mapped[str | None] = mapped_column(MEDIUMTEXT(), nullable=True)
    dataset_b_value: Mapped[str | None] = mapped_column(MEDIUMTEXT(), nullable=True)
    difference_description: Mapped[str] = mapped_column(String(1000), nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="reconciliation_details")
    result: Mapped[ReconciliationResult] = relationship(back_populates="details")
