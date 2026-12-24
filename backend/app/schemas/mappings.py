"""Pydantic schemas for column mapping profiles (05-api-blueprint.md §7)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import Field, field_validator

from app.core.enums import ComparisonType, Scenario
from app.schemas.common import StrictBaseModel, UTCDatetime


def format_tolerance_6(value: Decimal | str | None) -> str | None:
    """Format a tolerance decimal as a fixed 6-decimal-place string."""

    if value is None:
        return None
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return format(dec.quantize(Decimal("0.000001")), "f")


class MappingFieldIn(StrictBaseModel):
    dataset_a_column: str = Field(..., max_length=200)
    dataset_b_column: str = Field(..., max_length=200)
    is_key: bool = False
    comparison_type: ComparisonType
    normalize_case: bool = False
    normalize_whitespace: bool = True
    is_required: bool = False
    numeric_tolerance: Decimal | str | int | float | None = None
    date_formats: list[str] | None = None

    @field_validator("dataset_a_column", "dataset_b_column")
    @classmethod
    def _validate_col_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed or len(trimmed) > 200:
            raise ValueError("Column name must be between 1 and 200 characters.")
        return trimmed


class MappingCreateRequest(StrictBaseModel):
    name: str = Field(..., max_length=200)
    description: str | None = Field(default=None, max_length=500)
    scenario: Scenario = Scenario.CUSTOM
    fields: list[MappingFieldIn] = Field(..., min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Mapping name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class MappingDuplicateRequest(StrictBaseModel):
    name: str = Field(..., max_length=200)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Mapping name must be between 2 and 150 characters.")
        return trimmed


class MappingCreatorSummary(StrictBaseModel):
    id: int
    full_name: str


class MappingFieldOut(StrictBaseModel):
    id: int
    position: int
    dataset_a_column: str
    dataset_b_column: str
    is_key: bool
    comparison_type: ComparisonType
    normalize_case: bool
    normalize_whitespace: bool
    is_required: bool
    numeric_tolerance: str | None = None
    date_formats: list[str] | None = None


class MappingSummary(StrictBaseModel):
    id: int
    name: str
    description: str | None = None
    scenario: Scenario
    field_count: int
    key_fields: list[str]
    created_by: MappingCreatorSummary
    created_at: UTCDatetime
    updated_at: UTCDatetime


class MappingDetail(MappingSummary):
    fields: list[MappingFieldOut]


def field_rule_snapshot_dict(field: Any) -> dict[str, Any]:
    """Serialize a ``ColumnMappingField`` ORM row into a snapshot dict."""

    return {
        "position": field.position,
        "dataset_a_column": field.dataset_a_column,
        "dataset_b_column": field.dataset_b_column,
        "is_key": bool(field.is_key),
        "comparison_type": field.comparison_type,
        "normalize_whitespace": bool(field.normalize_whitespace),
        "normalize_case": bool(field.normalize_case),
        "is_required": bool(field.is_required),
        "numeric_tolerance": format_tolerance_6(field.numeric_tolerance),
        "date_formats": list(field.date_formats) if field.date_formats is not None else None,
    }
