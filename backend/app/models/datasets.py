"""Dataset and dataset-column models."""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, ascii_char
from app.models.mixins import CreatedAtMixin, TimestampMixin


class Dataset(TimestampMixin, Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_datasets_storage_key"),
        CheckConstraint("file_format IN ('csv', 'xlsx')", name="ck_datasets_file_format"),
        CheckConstraint("file_size_bytes > 0", name="ck_datasets_file_size"),
        CheckConstraint("row_count >= 0", name="ck_datasets_row_count"),
        CheckConstraint("column_count > 0", name="ck_datasets_column_count"),
        CheckConstraint(
            "exact_duplicate_group_count >= 0 AND exact_duplicate_row_count >= 0",
            name="ck_datasets_duplicate_counts",
        ),
        Index("ix_datasets_org_created", "organization_id", "created_at"),
        Index("ix_datasets_org_sha", "organization_id", "file_sha256"),
        Index("ix_datasets_uploaded_by", "uploaded_by_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_datasets_organization_id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_sha256: Mapped[str] = mapped_column(ascii_char(64), nullable=False)
    sheet_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)
    exact_duplicate_group_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    exact_duplicate_row_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    validation_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    uploaded_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_datasets_uploaded_by_id"),
        nullable=False,
    )

    organization: Mapped[Organization] = relationship(back_populates="datasets")
    uploader: Mapped[User] = relationship(back_populates="uploaded_datasets", foreign_keys=[uploaded_by_id])
    columns: Mapped[list[DatasetColumn]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True
    )
    jobs_as_dataset_a: Mapped[list[ReconciliationJob]] = relationship(
        back_populates="dataset_a",
        foreign_keys="ReconciliationJob.dataset_a_id",
    )
    jobs_as_dataset_b: Mapped[list[ReconciliationJob]] = relationship(
        back_populates="dataset_b",
        foreign_keys="ReconciliationJob.dataset_b_id",
    )


class DatasetColumn(CreatedAtMixin, Base):
    __tablename__ = "dataset_columns"
    __table_args__ = (
        UniqueConstraint("dataset_id", "name", name="uq_dataset_columns_dataset_name"),
        UniqueConstraint("dataset_id", "position", name="uq_dataset_columns_dataset_position"),
        CheckConstraint("position > 0", name="ck_dataset_columns_position"),
        CheckConstraint(
            "inferred_type IN ('integer', 'decimal', 'boolean', 'date', 'string', 'empty')",
            name="ck_dataset_columns_inferred_type",
        ),
        CheckConstraint("empty_count >= 0", name="ck_dataset_columns_empty_count"),
        CheckConstraint("distinct_count >= 0", name="ck_dataset_columns_distinct_count"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("datasets.id", ondelete="CASCADE", name="fk_dataset_columns_dataset_id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    inferred_type: Mapped[str] = mapped_column(String(20), nullable=False)
    empty_count: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    type_counts: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), nullable=False)
    sample_values: Mapped[list[str]] = mapped_column(JSON(none_as_null=True), nullable=False)

    dataset: Mapped[Dataset] = relationship(back_populates="columns")
