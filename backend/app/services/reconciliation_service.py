"""Reconciliation job creation, listing, detail, and batched results service."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.enums import (
    Classification,
    DetailType,
    ExceptionCategory,
    ExceptionStatus,
    JobStatus,
    Scenario,
    SortOrder,
)
from app.core.errors import ConflictError, ErrorCode, NotFoundError, ValidationAppError
from app.core.pagination import Page, escape_like, normalize_search_query, resolve_sort_column
from app.models.datasets import Dataset, DatasetColumn
from app.models.exceptions import ExceptionRecord
from app.models.identity import User
from app.models.mappings import ColumnMapping, ColumnMappingField
from app.models.reconciliation import ReconciliationDetail, ReconciliationJob, ReconciliationResult
from app.schemas.mappings import field_rule_snapshot_dict
from app.schemas.reconciliation import (
    DatasetRef,
    JobCounts,
    JobDetail,
    JobSummary,
    ResultDetailOut,
    ResultItem,
    UserRef,
)
from app.services.audit_service import record_audit_event

JOB_SORT_ALLOWLIST = {
    "created_at": ReconciliationJob.created_at,
    "name": ReconciliationJob.name,
    "completed_at": ReconciliationJob.completed_at,
    "success_rate": ReconciliationJob.success_rate,
}

RESULT_SORT_ALLOWLIST = {
    "id": ReconciliationResult.id,
    "record_key": ReconciliationResult.record_key,
    "classification": ReconciliationResult.classification,
    "difference_count": ReconciliationResult.difference_count,
}


def _strip_storage_key(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Never return internal ``storage_key`` values in API responses."""

    if not snapshot:
        return {}
    return {k: v for k, v in snapshot.items() if k != "storage_key"}


def _compute_duration_ms(job: ReconciliationJob) -> int | None:
    end = job.completed_at or job.failed_at
    if job.started_at is None or end is None:
        return None
    return max(0, int(round((end - job.started_at).total_seconds() * 1000)))


def _dataset_snapshot(dataset: Dataset) -> dict[str, Any]:
    return {
        "id": dataset.id,
        "name": dataset.name,
        "original_filename": dataset.original_filename,
        "file_format": dataset.file_format,
        "file_sha256": dataset.file_sha256,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "sheet_name": dataset.sheet_name,
        "storage_key": dataset.storage_key,  # stripped at API serialization boundary
    }


def _job_to_summary(job: ReconciliationJob, creator_name: str) -> JobSummary:
    snap_a = job.dataset_a_snapshot or {}
    snap_b = job.dataset_b_snapshot or {}
    return JobSummary(
        id=job.id,
        name=job.name,
        status=JobStatus(job.status),
        scenario=Scenario(job.scenario),
        dataset_a=DatasetRef(id=job.dataset_a_id, name=str(snap_a.get("name", f"Dataset {job.dataset_a_id}"))),
        dataset_b=DatasetRef(id=job.dataset_b_id, name=str(snap_b.get("name", f"Dataset {job.dataset_b_id}"))),
        created_by=UserRef(id=job.created_by_id, full_name=creator_name),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        failed_at=job.failed_at,
        attempt_count=job.attempt_count,
        retry_count=job.retry_count,
        next_attempt_at=job.next_attempt_at,
        duration_ms=_compute_duration_ms(job),
        rows_a=job.rows_a,
        rows_b=job.rows_b,
        result_count=job.result_count,
        counts=JobCounts(
            matched=job.matched_count,
            mismatched=job.mismatched_count,
            missing_in_a=job.missing_in_a_count,
            missing_in_b=job.missing_in_b_count,
            duplicate=job.duplicate_count,
            invalid=job.invalid_count,
            unprocessed=job.unprocessed_count,
        ),
        success_rate=float(job.success_rate) if job.success_rate is not None else None,
        error_message=job.error_message,
    )


def _job_to_detail(db: Session, job: ReconciliationJob) -> JobDetail:
    creator = db.get(User, job.created_by_id)
    creator_name = creator.full_name if creator is not None else "Unknown"
    summary = _job_to_summary(job, creator_name)
    return JobDetail(
        **summary.model_dump(),
        config_snapshot=_strip_storage_key(job.config_snapshot),
        dataset_a_snapshot=_strip_storage_key(job.dataset_a_snapshot),
        dataset_b_snapshot=_strip_storage_key(job.dataset_b_snapshot),
    )


def _get_scoped_job(db: Session, org_id: int, job_id: int) -> ReconciliationJob:
    job = db.execute(
        select(ReconciliationJob).where(
            ReconciliationJob.id == job_id,
            ReconciliationJob.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("Reconciliation job not found.", code=ErrorCode.NOT_FOUND)
    return job


def create_reconciliation_job(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    name: str,
    dataset_a_id: int,
    dataset_b_id: int,
    mapping_id: int,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> JobDetail:
    """Validate ownership/compatibility, snapshot config & datasets, and queue the job."""

    if dataset_a_id == dataset_b_id:
        raise ValidationAppError(
            "Dataset A and Dataset B must be different datasets.",
            code=ErrorCode.DATASET_PAIR_INVALID,
            details=[{"field": "dataset_b_id", "message": "Choose two distinct datasets."}],
        )

    org_id = org_ctx.organization_id
    dataset_a = db.execute(
        select(Dataset).where(Dataset.id == dataset_a_id, Dataset.organization_id == org_id)
    ).scalar_one_or_none()
    if dataset_a is None:
        raise NotFoundError("Dataset A not found.", code=ErrorCode.NOT_FOUND)

    dataset_b = db.execute(
        select(Dataset).where(Dataset.id == dataset_b_id, Dataset.organization_id == org_id)
    ).scalar_one_or_none()
    if dataset_b is None:
        raise NotFoundError("Dataset B not found.", code=ErrorCode.NOT_FOUND)

    mapping = db.execute(
        select(ColumnMapping).where(ColumnMapping.id == mapping_id, ColumnMapping.organization_id == org_id)
    ).scalar_one_or_none()
    if mapping is None:
        raise NotFoundError("Column mapping not found.", code=ErrorCode.NOT_FOUND)

    fields = list(
        db.execute(
            select(ColumnMappingField)
            .where(ColumnMappingField.mapping_id == mapping.id)
            .order_by(ColumnMappingField.position.asc())
        ).scalars().all()
    )
    cols_a = list(
        db.execute(
            select(DatasetColumn.name)
            .where(DatasetColumn.dataset_id == dataset_a.id)
            .order_by(DatasetColumn.position.asc())
        ).scalars().all()
    )
    cols_b = list(
        db.execute(
            select(DatasetColumn.name)
            .where(DatasetColumn.dataset_id == dataset_b.id)
            .order_by(DatasetColumn.position.asc())
        ).scalars().all()
    )
    set_a, set_b = set(cols_a), set(cols_b)

    missing_details: list[dict[str, str]] = []
    for f in fields:
        if f.dataset_a_column not in set_a:
            missing_details.append(
                {"field": "dataset_a", "message": f"Missing column '{f.dataset_a_column}'."}
            )
        if f.dataset_b_column not in set_b:
            missing_details.append(
                {"field": "dataset_b", "message": f"Missing column '{f.dataset_b_column}'."}
            )
    if missing_details:
        raise ValidationAppError(
            "Mapping columns do not exist in the selected datasets.",
            code=ErrorCode.MAPPING_INCOMPATIBLE,
            details=missing_details,
        )

    mapped_a = {f.dataset_a_column for f in fields}
    mapped_b = {f.dataset_b_column for f in fields}
    config_snapshot = {
        "schema_version": 1,
        "mapping": {
            "id": mapping.id,
            "name": mapping.name,
            "scenario": mapping.scenario,
        },
        "key_fields": [f.dataset_a_column for f in fields if f.is_key],
        "fields": [field_rule_snapshot_dict(f) for f in fields],
        "ignored_columns": {
            "a": [c for c in cols_a if c not in mapped_a],
            "b": [c for c in cols_b if c not in mapped_b],
        },
    }

    now = clock()
    job = ReconciliationJob(
        organization_id=org_id,
        name=name,
        scenario=mapping.scenario,
        dataset_a_id=dataset_a.id,
        dataset_b_id=dataset_b.id,
        mapping_id=mapping.id,
        created_by_id=org_ctx.principal.user.id,
        status=JobStatus.QUEUED.value,
        config_snapshot=config_snapshot,
        dataset_a_snapshot=_dataset_snapshot(dataset_a),
        dataset_b_snapshot=_dataset_snapshot(dataset_b),
        attempt_count=0,
        retry_count=0,
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    db.flush()

    record_audit_event(
        db,
        action="reconciliation.created",
        summary=f"Queued reconciliation job '{job.name}'.",
        organization_id=org_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="reconciliation_job",
        entity_id=job.id,
        metadata={
            "dataset_a_id": dataset_a.id,
            "dataset_b_id": dataset_b.id,
            "mapping_id": mapping.id,
            "scenario": mapping.scenario,
        },
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _job_to_detail(db, job)


def list_jobs(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    q: str | None = None,
    status_filter: JobStatus | None = None,
    scenario: Scenario | None = None,
    dataset_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = "created_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[JobSummary]:
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=JOB_SORT_ALLOWLIST,
        default_key="created_at",
        sort_order=sort_order,
    )

    stmt = (
        select(ReconciliationJob, User.full_name)
        .join(User, User.id == ReconciliationJob.created_by_id)
        .where(ReconciliationJob.organization_id == org_ctx.organization_id)
    )
    if search:
        stmt = stmt.where(ReconciliationJob.name.like(f"%{escape_like(search)}%", escape="!"))
    if status_filter is not None:
        stmt = stmt.where(ReconciliationJob.status == status_filter.value)
    if scenario is not None:
        stmt = stmt.where(ReconciliationJob.scenario == scenario.value)
    if dataset_id is not None:
        stmt = stmt.where(
            or_(
                ReconciliationJob.dataset_a_id == dataset_id,
                ReconciliationJob.dataset_b_id == dataset_id,
            )
        )
    if date_from is not None:
        stmt = stmt.where(ReconciliationJob.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        stmt = stmt.where(ReconciliationJob.created_at <= datetime.combine(date_to, time.max))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, ReconciliationJob.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [_job_to_summary(job, creator_name) for job, creator_name in rows]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def get_job_detail(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    job_id: int,
) -> JobDetail:
    job = _get_scoped_job(db, org_ctx.organization_id, job_id)
    return _job_to_detail(db, job)


def get_job_results(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    job_id: int,
    classification: Classification | None = None,
    q: str | None = None,
    sort_by: str = "id",
    sort_order: SortOrder = SortOrder.ASC,
    page: int = 1,
    page_size: int = 20,
) -> Page[ResultItem]:
    """Return paginated result groups using two queries (no N+1)."""

    job = _get_scoped_job(db, org_ctx.organization_id, job_id)
    if job.status != JobStatus.COMPLETED.value:
        raise ConflictError(
            "Results are available only for completed jobs.",
            code=ErrorCode.RESULTS_NOT_READY,
            details=[{"field": "status", "message": "Results are available only for completed jobs."}],
        )

    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=RESULT_SORT_ALLOWLIST,
        default_key="id",
        sort_order=sort_order,
    )

    stmt = select(ReconciliationResult).where(
        ReconciliationResult.organization_id == org_ctx.organization_id,
        ReconciliationResult.job_id == job.id,
    )
    if classification is not None:
        stmt = stmt.where(ReconciliationResult.classification == classification.value)
    if search:
        stmt = stmt.where(ReconciliationResult.record_key.like(f"%{escape_like(search)}%", escape="!"))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    # Query 1: paginated results.
    results = list(
        db.execute(
            stmt.order_by(order_clause, ReconciliationResult.id.asc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).scalars().all()
    )

    result_ids = [r.id for r in results]
    details_by_result: dict[int, list[ReconciliationDetail]] = {}
    exceptions_by_result: dict[int, ExceptionRecord] = {}

    if result_ids:
        # Query 2: batched details and exceptions for the returned result IDs.
        details = db.execute(
            select(ReconciliationDetail)
            .where(ReconciliationDetail.result_id.in_(result_ids))
            .order_by(ReconciliationDetail.result_id.asc(), ReconciliationDetail.id.asc())
        ).scalars().all()
        for d in details:
            details_by_result.setdefault(d.result_id, []).append(d)

        exceptions = db.execute(
            select(ExceptionRecord).where(ExceptionRecord.result_id.in_(result_ids))
        ).scalars().all()
        for exc in exceptions:
            exceptions_by_result[exc.result_id] = exc

    items: list[ResultItem] = []
    for r in results:
        exc = exceptions_by_result.get(r.id)
        items.append(
            ResultItem(
                id=r.id,
                record_key=r.record_key,
                classification=Classification(r.classification),
                exception_category=ExceptionCategory(exc.category) if exc is not None else None,
                exception_id=exc.id if exc is not None else None,
                exception_status=ExceptionStatus(exc.status) if exc is not None else None,
                difference_count=r.difference_count,
                row_numbers_a=list(r.row_numbers_a) if r.row_numbers_a is not None else None,
                row_numbers_b=list(r.row_numbers_b) if r.row_numbers_b is not None else None,
                details=[
                    ResultDetailOut(
                        id=d.id,
                        field_name=d.field_name,
                        detail_type=DetailType(d.detail_type),
                        dataset_a_value=d.dataset_a_value,
                        dataset_b_value=d.dataset_b_value,
                        difference_description=d.difference_description,
                    )
                    for d in details_by_result.get(r.id, ())
                ],
            )
        )

    return Page.create(items=items, page=page, page_size=page_size, total=total)
