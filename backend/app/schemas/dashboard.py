"""Pydantic schemas for the organization analytics dashboard (05-api-blueprint.md §11)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.core.enums import ExceptionCategory, Scenario
from app.schemas.common import StrictBaseModel, UTCDatetime
from app.schemas.reconciliation import JobSummary


class DashboardWindow(StrictBaseModel):
    days: int
    date_from: date
    date_to: date
    scenario: Scenario | None = None


class DashboardSummary(StrictBaseModel):
    total_jobs: int
    completed_jobs: int
    running_jobs: int
    queued_jobs: int
    failed_jobs: int
    total_records_processed: int
    result_groups: int
    matched: int
    mismatched: int
    missing: int
    missing_in_a: int
    missing_in_b: int
    duplicate: int
    invalid: int
    unprocessed: int
    open_exceptions: int
    resolved_exceptions: int
    success_rate: float | None = None


class DashboardTrendPoint(StrictBaseModel):
    date: date
    jobs_completed: int
    records_processed: int
    result_groups: int
    matched: int
    mismatched: int
    missing: int
    duplicate: int
    success_rate: float | None = None


class DashboardExceptionDistributionItem(StrictBaseModel):
    category: ExceptionCategory
    count: int


class DashboardActivityActor(StrictBaseModel):
    id: int
    full_name: str


class DashboardActivityItem(StrictBaseModel):
    id: int
    action: str
    summary: str
    actor: DashboardActivityActor | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    created_at: UTCDatetime


class DashboardResponse(StrictBaseModel):
    generated_at: UTCDatetime
    window: DashboardWindow
    summary: DashboardSummary
    trend: list[DashboardTrendPoint]
    exception_distribution: list[DashboardExceptionDistributionItem]
    recent_jobs: list[JobSummary]
    recent_activity: list[DashboardActivityItem]
