"""Organization analytics dashboard service (05-api-blueprint.md §11)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.enums import ExceptionCategory, ExceptionStatus, JobStatus, Scenario
from app.models.audit import AuditLog
from app.models.exceptions import ExceptionRecord
from app.models.identity import User
from app.models.reconciliation import ReconciliationJob
from app.schemas.dashboard import (
    DashboardActivityActor,
    DashboardActivityItem,
    DashboardExceptionDistributionItem,
    DashboardResponse,
    DashboardSummary,
    DashboardTrendPoint,
    DashboardWindow,
)
from app.services.reconciliation_service import _job_to_summary

_FIXED_CATEGORY_ORDER: tuple[ExceptionCategory, ...] = (
    ExceptionCategory.FIELD_MISMATCH,
    ExceptionCategory.MISSING_IN_A,
    ExceptionCategory.MISSING_IN_B,
    ExceptionCategory.DUPLICATE_KEY,
    ExceptionCategory.INVALID_DATA,
    ExceptionCategory.UNPROCESSED,
)

_OPEN_STATUSES = (
    ExceptionStatus.OPEN.value,
    ExceptionStatus.IN_PROGRESS.value,
    ExceptionStatus.REOPENED.value,
)
_RESOLVED_STATUSES = (
    ExceptionStatus.RESOLVED.value,
    ExceptionStatus.CLOSED.value,
)


def _calc_rate(matched: int, total: int) -> float | None:
    if total <= 0:
        return None
    rate = (Decimal(matched) / Decimal(total)) * Decimal("100")
    return float(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def build_dashboard(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    days: int = 30,
    scenario: Scenario | None = None,
    clock: Clock = utcnow,
) -> DashboardResponse:
    """Compute all-time summary and UTC-windowed analytics with bounded SQL queries."""

    org_id = org_ctx.organization_id
    now = clock()
    date_to: date = now.date()
    date_from: date = date_to - timedelta(days=days - 1)
    win_start = datetime.combine(date_from, time.min)
    win_end = datetime.combine(date_to, time.max)

    # 1. All-time job counts & completed-job aggregate sums (unaffected by days/scenario).
    is_completed = ReconciliationJob.status == JobStatus.COMPLETED.value
    job_agg = db.execute(
        select(
            func.count(ReconciliationJob.id),
            func.coalesce(func.sum(case((is_completed, 1), else_=0)), 0),
            func.coalesce(func.sum(case((ReconciliationJob.status == JobStatus.RUNNING.value, 1), else_=0)), 0),
            func.coalesce(func.sum(case((ReconciliationJob.status == JobStatus.QUEUED.value, 1), else_=0)), 0),
            func.coalesce(func.sum(case((ReconciliationJob.status == JobStatus.FAILED.value, 1), else_=0)), 0),
            func.coalesce(
                func.sum(
                    case(
                        (is_completed, func.coalesce(ReconciliationJob.rows_a, 0) + func.coalesce(ReconciliationJob.rows_b, 0)),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(func.sum(case((is_completed, func.coalesce(ReconciliationJob.result_count, 0)), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.matched_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.mismatched_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.missing_in_a_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.missing_in_b_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.duplicate_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.invalid_count), else_=0)), 0),
            func.coalesce(func.sum(case((is_completed, ReconciliationJob.unprocessed_count), else_=0)), 0),
        ).where(ReconciliationJob.organization_id == org_id)
    ).one()

    (
        total_jobs,
        completed_jobs,
        running_jobs,
        queued_jobs,
        failed_jobs,
        total_records,
        result_groups,
        matched,
        mismatched,
        missing_in_a,
        missing_in_b,
        duplicate,
        invalid,
        unprocessed,
    ) = (int(v) for v in job_agg)

    # 2. All-time open vs resolved exception totals (unaffected by days/scenario).
    exc_agg = db.execute(
        select(
            func.coalesce(func.sum(case((ExceptionRecord.status.in_(_OPEN_STATUSES), 1), else_=0)), 0),
            func.coalesce(func.sum(case((ExceptionRecord.status.in_(_RESOLVED_STATUSES), 1), else_=0)), 0),
        ).where(ExceptionRecord.organization_id == org_id)
    ).one()
    open_exceptions = int(exc_agg[0])
    resolved_exceptions = int(exc_agg[1])

    summary = DashboardSummary(
        total_jobs=total_jobs,
        completed_jobs=completed_jobs,
        running_jobs=running_jobs,
        queued_jobs=queued_jobs,
        failed_jobs=failed_jobs,
        total_records_processed=total_records,
        result_groups=result_groups,
        matched=matched,
        mismatched=mismatched,
        missing=missing_in_a + missing_in_b,
        missing_in_a=missing_in_a,
        missing_in_b=missing_in_b,
        duplicate=duplicate,
        invalid=invalid,
        unprocessed=unprocessed,
        open_exceptions=open_exceptions,
        resolved_exceptions=resolved_exceptions,
        success_rate=_calc_rate(matched, result_groups),
    )

    # 3. Windowed trend (grouped in Python by UTC date for MySQL & SQLite parity).
    trend_stmt = select(
        ReconciliationJob.completed_at,
        ReconciliationJob.rows_a,
        ReconciliationJob.rows_b,
        ReconciliationJob.result_count,
        ReconciliationJob.matched_count,
        ReconciliationJob.mismatched_count,
        ReconciliationJob.missing_in_a_count,
        ReconciliationJob.missing_in_b_count,
        ReconciliationJob.duplicate_count,
    ).where(
        ReconciliationJob.organization_id == org_id,
        ReconciliationJob.status == JobStatus.COMPLETED.value,
        ReconciliationJob.completed_at.is_not(None),
        ReconciliationJob.completed_at >= win_start,
        ReconciliationJob.completed_at <= win_end,
    )
    if scenario is not None:
        trend_stmt = trend_stmt.where(ReconciliationJob.scenario == scenario.value)

    day_buckets: dict[date, list[int]] = {}
    for row in db.execute(trend_stmt).all():
        d = row[0].date()
        bucket = day_buckets.setdefault(d, [0, 0, 0, 0, 0, 0, 0])
        bucket[0] += 1
        bucket[1] += int(row[1] or 0) + int(row[2] or 0)
        bucket[2] += int(row[3] or 0)
        bucket[3] += int(row[4] or 0)
        bucket[4] += int(row[5] or 0)
        bucket[5] += int(row[6] or 0) + int(row[7] or 0)
        bucket[6] += int(row[8] or 0)

    trend: list[DashboardTrendPoint] = []
    for offset in range(days):
        day = date_from + timedelta(days=offset)
        b = day_buckets.get(day, [0, 0, 0, 0, 0, 0, 0])
        trend.append(
            DashboardTrendPoint(
                date=day,
                jobs_completed=b[0],
                records_processed=b[1],
                result_groups=b[2],
                matched=b[3],
                mismatched=b[4],
                missing=b[5],
                duplicate=b[6],
                success_rate=_calc_rate(b[3], b[2]),
            )
        )

    # 4. Windowed exception distribution across all 6 fixed categories.
    dist_stmt = (
        select(ExceptionRecord.category, func.count(ExceptionRecord.id))
        .join(ReconciliationJob, ReconciliationJob.id == ExceptionRecord.job_id)
        .where(
            ExceptionRecord.organization_id == org_id,
            ExceptionRecord.created_at >= win_start,
            ExceptionRecord.created_at <= win_end,
        )
        .group_by(ExceptionRecord.category)
    )
    if scenario is not None:
        dist_stmt = dist_stmt.where(ReconciliationJob.scenario == scenario.value)

    dist_map = {str(cat): int(cnt) for cat, cnt in db.execute(dist_stmt).all()}
    exception_distribution = [
        DashboardExceptionDistributionItem(category=cat, count=dist_map.get(cat.value, 0))
        for cat in _FIXED_CATEGORY_ORDER
    ]

    # 5. Recent jobs (5 newest created in window matching scenario, any status).
    recent_jobs_stmt = (
        select(ReconciliationJob, User.full_name)
        .join(User, User.id == ReconciliationJob.created_by_id)
        .where(
            ReconciliationJob.organization_id == org_id,
            ReconciliationJob.created_at >= win_start,
            ReconciliationJob.created_at <= win_end,
        )
    )
    if scenario is not None:
        recent_jobs_stmt = recent_jobs_stmt.where(ReconciliationJob.scenario == scenario.value)
    recent_job_rows = db.execute(
        recent_jobs_stmt.order_by(ReconciliationJob.created_at.desc(), ReconciliationJob.id.desc()).limit(5)
    ).all()
    recent_jobs = [_job_to_summary(job, creator_name) for job, creator_name in recent_job_rows]

    # 6. Recent activity (8 newest org audit entries in window, NOT filtered by scenario).
    activity_rows = db.execute(
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(
            AuditLog.organization_id == org_id,
            AuditLog.created_at >= win_start,
            AuditLog.created_at <= win_end,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(8)
    ).all()
    recent_activity = [
        DashboardActivityItem(
            id=log.id,
            action=log.action,
            summary=log.summary,
            actor=(
                DashboardActivityActor(id=log.actor_user_id, full_name=actor_name or "Unknown user")
                if log.actor_user_id is not None
                else None
            ),
            entity_type=log.entity_type,
            entity_id=str(log.entity_id) if log.entity_id is not None else None,
            created_at=log.created_at,
        )
        for log, actor_name in activity_rows
    ]

    return DashboardResponse(
        generated_at=now,
        window=DashboardWindow(days=days, date_from=date_from, date_to=date_to, scenario=scenario),
        summary=summary,
        trend=trend,
        exception_distribution=exception_distribution,
        recent_jobs=recent_jobs,
        recent_activity=recent_activity,
    )
