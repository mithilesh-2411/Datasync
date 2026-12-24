"""Column mapping models."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS
from app.models.mixins import TimestampMixin

_SCENARIO_CHECK = "scenario IN ('employee', 'financial', 'inventory', 'customer', 'custom')"


class ColumnMapping(TimestampMixin, Base):
    __tablename__ = "column_mappings"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_column_mappings_org_name"),
        CheckConstraint(_SCENARIO_CHECK, name="ck_column_mappings_scenario"),
        Index("ix_column_mappings_org_updated", "organization_id", "updated_at"),
        Index("ix_column_mappings_created_by", "created_by_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_column_mappings_organization_id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scenario: Mapped[str] = mapped_column(
        String(30), nullable=False, default="custom", server_default=text("'custom'")
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_column_mappings_created_by_id"),
        nullable=False,
    )

    organization: Mapped[Organization] = relationship(back_populates="column_mappings")
    creator: Mapped[User] = relationship(back_populates="created_mappings", foreign_keys=[created_by_id])
    fields: Mapped[list[ColumnMappingField]] = relationship(
        back_populates="mapping",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ColumnMappingField.position",
    )
    jobs: Mapped[list[ReconciliationJob]] = relationship(back_populates="mapping", passive_deletes=True)


class ColumnMappingField(TimestampMixin, Base):
    __tablename__ = "column_mapping_fields"
    __table_args__ = (
        UniqueConstraint("mapping_id", "dataset_a_column", name="uq_mapping_fields_a"),
        UniqueConstraint("mapping_id", "dataset_b_column", name="uq_mapping_fields_b"),
        UniqueConstraint("mapping_id", "position", name="uq_mapping_fields_position"),
        CheckConstraint("position > 0", name="ck_mapping_fields_position"),
        CheckConstraint(
            "comparison_type IN ('string', 'number', 'date', 'boolean')",
            name="ck_mapping_fields_type",
        ),
        CheckConstraint(
            "(numeric_tolerance IS NULL) OR (comparison_type = 'number' AND numeric_tolerance >= 0)",
            name="ck_mapping_fields_tolerance",
        ),
        CheckConstraint(
            "(date_formats IS NULL) OR (comparison_type = 'date')",
            name="ck_mapping_fields_dates",
        ),
        CheckConstraint(
            "(is_key = FALSE) OR (comparison_type = 'string')",
            name="ck_mapping_fields_key_string",
        ),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mapping_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("column_mappings.id", ondelete="CASCADE", name="fk_column_mapping_fields_mapping_id"),
        nullable=False,
    )
    dataset_a_column: Mapped[str] = mapped_column(String(200), nullable=False)
    dataset_b_column: Mapped[str] = mapped_column(String(200), nullable=False)
    is_key: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    comparison_type: Mapped[str] = mapped_column(String(20), nullable=False)
    normalize_case: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    normalize_whitespace: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    numeric_tolerance: Mapped[Decimal | None] = mapped_column(Numeric(21, 6), nullable=True)
    date_formats: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    mapping: Mapped[ColumnMapping] = relationship(back_populates="fields")
