"""Pydantic schemas for report generation and library (05-api-blueprint.md §10)."""

from __future__ import annotations

from app.core.enums import JobStatus, ReportFormat, ReportStatus, Scenario
from app.schemas.common import StrictBaseModel, UTCDatetime


class ReportCreateRequest(StrictBaseModel):
    job_id: int
    format: ReportFormat


class ReportOrgRef(StrictBaseModel):
    id: int
    name: str


class ReportJobRef(StrictBaseModel):
    id: int
    name: str
    status: JobStatus
    scenario: Scenario


class ReportUserRef(StrictBaseModel):
    id: int
    full_name: str


class ReportDetail(StrictBaseModel):
    id: int
    organization: ReportOrgRef
    job: ReportJobRef
    format: ReportFormat
    status: ReportStatus
    download_filename: str
    file_size_bytes: int | None = None
    file_sha256: str | None = None
    row_limit_applied: int | None = None
    error_message: str | None = None
    generated_by: ReportUserRef
    created_at: UTCDatetime
