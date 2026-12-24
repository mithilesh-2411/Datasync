"""Pydantic schemas for dataset upload, metadata, column profiles, and previews."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator, model_validator

from app.core.enums import FileFormat, InferredType
from app.schemas.common import StrictBaseModel, UTCDatetime


class DatasetUploaderSummary(StrictBaseModel):
    id: int
    full_name: str


class DatasetSummary(StrictBaseModel):
    """Public dataset metadata. ``storage_key`` is never exposed."""

    id: int
    name: str
    description: str | None = None
    original_filename: str
    file_format: FileFormat
    mime_type: str
    file_size_bytes: int
    file_sha256: str
    sheet_name: str | None = None
    row_count: int
    column_count: int
    exact_duplicate_group_count: int
    exact_duplicate_row_count: int
    uploaded_by: DatasetUploaderSummary
    created_at: UTCDatetime
    updated_at: UTCDatetime


class DatasetColumnOut(StrictBaseModel):
    name: str
    position: int
    inferred_type: InferredType
    empty_count: int
    distinct_count: int
    type_counts: dict[str, int]
    sample_values: list[str]


class DatasetDetail(DatasetSummary):
    columns: list[DatasetColumnOut]
    validation_summary: dict[str, Any] | None = None


class DatasetPreviewResponse(StrictBaseModel):
    columns: list[str]
    items: list[dict[str, str | None]]
    page: int
    page_size: int
    total: int
    pages: int


class DatasetUpdateRequest(StrictBaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Dataset name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> DatasetUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Dataset name cannot be null.")
        return self
