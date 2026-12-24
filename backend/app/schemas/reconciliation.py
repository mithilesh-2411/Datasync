"""Pydantic schemas for reconciliation jobs and results (05-api-blueprint.md §8)."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from app.core.enums import (
    Classification,
    DetailType,
    ExceptionCategory,
    ExceptionStatus,
    JobStatus,
    Scenario,
)
from app.schemas.common import StrictBaseModel, UTCDatetime


class ReconciliationCreateRequest(StrictBaseModel):
    name: str = Field(..., max_length=200)
    dataset_a_id: int = Field(..., ge=1)
    dataset_b_id: int = Field(..., ge=1)
    mapping_id: int = Field(..., ge=1)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Job name must be between 2 and 150 characters.")
        return trimmed


class DatasetRef(StrictBaseModel):
    id: int
    name: str


class UserRef(StrictBaseModel):
    id: int
    full_name: str


class JobCounts(StrictBaseModel):
    matched: int = 0
    mismatched: int = 0
    missing_in_a: int = 0
    missing_in_b: int = 0
    duplicate: int = 0
    invalid: int = 0
    unprocessed: int = 0


class JobSummary(StrictBaseModel):
    id: int
    name: str
    status: JobStatus
    scenario: Scenario
    dataset_a: DatasetRef
    dataset_b: DatasetRef
    created_by: UserRef
    created_at: UTCDatetime
    started_at: UTCDatetime | None = None
    completed_at: UTCDatetime | None = None
    failed_at: UTCDatetime | None = None
    attempt_count: int
    retry_count: int
    next_attempt_at: UTCDatetime | None = None
    duration_ms: int | None = None
    rows_a: int | None = None
    rows_b: int | None = None
    result_count: int | None = None
    counts: JobCounts
    success_rate: float | None = None
    error_message: str | None = None


class JobDetail(JobSummary):
    config_snapshot: dict[str, Any]
    dataset_a_snapshot: dict[str, Any]
    dataset_b_snapshot: dict[str, Any]


class ResultDetailOut(StrictBaseModel):
    id: int
    field_name: str | None = None
    detail_type: DetailType
    dataset_a_value: str | None = None
    dataset_b_value: str | None = None
    difference_description: str


class ResultItem(StrictBaseModel):
    id: int
    record_key: str | None = None
    classification: Classification
    exception_category: ExceptionCategory | None = None
    exception_id: int | None = None
    exception_status: ExceptionStatus | None = None
    difference_count: int
    row_numbers_a: list[int] | None = None
    row_numbers_b: list[int] | None = None
    details: list[ResultDetailOut]
