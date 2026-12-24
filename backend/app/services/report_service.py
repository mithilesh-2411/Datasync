"""Report generation, metadata library, and streaming download service (05-api-blueprint.md §10)."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import date, datetime, time
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.core.enums import JobStatus, ReportFormat, ReportStatus, Scenario, SortOrder
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError
from app.core.pagination import Page, resolve_sort_column
from app.models.exceptions import ExceptionComment, ExceptionRecord
from app.models.identity import Organization, User
from app.models.reconciliation import ReconciliationDetail, ReconciliationJob, ReconciliationResult
from app.models.reporting import Report
from app.processing.storage import LocalFileStorage
from app.reporting.generator import (
    CONTENT_TYPES,
    ReportDetailLine,
    ReportExceptionInfo,
    ReportPayload,
    ReportResultLine,
    generate_report_bytes,
)
from app.schemas.reports import ReportDetail, ReportJobRef, ReportOrgRef, ReportUserRef
from app.services.audit_service import record_audit_event, record_standalone_audit_event

logger = logging.getLogger(__name__)

REPORT_SORT_ALLOWLIST = {
    "created_at": Report.created_at,
    "format": Report.format,
    "status": Report.status,
}


def _iso_z(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.replace(microsecond=0).isoformat() + "Z"


def _strip_storage_key(snapshot: dict | None) -> dict:
    if not snapshot:
        return {}
    return {k: v for k, v in snapshot.items() if k != "storage_key"}


def _report_to_detail(
    report: Report,
    *,
    org_name: str,
    job: ReconciliationJob,
    generator_name: str,
) -> ReportDetail:
    return ReportDetail(
        id=report.id,
        organization=ReportOrgRef(id=report.organization_id, name=org_name),
        job=ReportJobRef(
            id=job.id,
            name=job.name,
            status=JobStatus(job.status),
            scenario=Scenario(job.scenario),
        ),
        format=ReportFormat(report.format),
        status=ReportStatus(report.status),
        download_filename=report.download_filename,
        file_size_bytes=report.file_size_bytes,
        file_sha256=report.file_sha256,
        row_limit_applied=report.row_limit_applied,
        error_message=report.error_message,
        generated_by=ReportUserRef(id=report.generated_by_id, full_name=generator_name),
        created_at=report.created_at,
    )


def _gather_report_payload(
    db: Session,
    *,
    report_id: int,
    org: Organization,
    job: ReconciliationJob,
    generator_name: str,
    now: datetime,
) -> ReportPayload:
    """Gather all report evidence strictly from database rows (never touches source files)."""

    results = list(
        db.execute(
            select(ReconciliationResult)
            .where(
                ReconciliationResult.organization_id == org.id,
                ReconciliationResult.job_id == job.id,
            )
            .order_by(ReconciliationResult.id.asc())
        ).scalars().all()
    )
    result_ids = [r.id for r in results]

    details_by_result: dict[int, list[ReconciliationDetail]] = {}
    exceptions_by_result: dict[int, ExceptionRecord] = {}
    assignee_ids: set[int] = set()
    exc_ids: list[int] = []

    if result_ids:
        for d in db.execute(
            select(ReconciliationDetail)
            .where(ReconciliationDetail.result_id.in_(result_ids))
            .order_by(ReconciliationDetail.result_id.asc(), ReconciliationDetail.id.asc())
        ).scalars().all():
            details_by_result.setdefault(d.result_id, []).append(d)

        for exc in db.execute(
            select(ExceptionRecord).where(ExceptionRecord.result_id.in_(result_ids))
        ).scalars().all():
            exceptions_by_result[exc.result_id] = exc
            exc_ids.append(exc.id)
            if exc.assignee_id is not None:
                assignee_ids.add(exc.assignee_id)

    comments_count_by_exc: dict[int, int] = {}
    if exc_ids:
        for eid, cnt in db.execute(
            select(ExceptionComment.exception_id, func.count(ExceptionComment.id))
            .where(ExceptionComment.exception_id.in_(exc_ids))
            .group_by(ExceptionComment.exception_id)
        ).all():
            comments_count_by_exc[int(eid)] = int(cnt)

    assignees_by_id: dict[int, str] = {}
    if assignee_ids:
        for uid, full_name in db.execute(
            select(User.id, User.full_name).where(User.id.in_(assignee_ids))
        ).all():
            assignees_by_id[int(uid)] = str(full_name)

    report_lines: list[ReportResultLine] = []
    for r in results:
        exc = exceptions_by_result.get(r.id)
        exc_info = (
            ReportExceptionInfo(
                exception_id=exc.id,
                category=exc.category,
                status=exc.status,
                title=exc.title,
                assignee_name=assignees_by_id.get(exc.assignee_id) if exc.assignee_id else None,
                resolved_at_iso=_iso_z(exc.resolved_at) if exc.resolved_at else None,
                closed_at_iso=_iso_z(exc.closed_at) if exc.closed_at else None,
                comments_count=comments_count_by_exc.get(exc.id, 0),
            )
            if exc is not None
            else None
        )
        det_lines = [
            ReportDetailLine(
                detail_id=d.id,
                field_name=d.field_name,
                detail_type=d.detail_type,
                dataset_a_value=d.dataset_a_value,
                dataset_b_value=d.dataset_b_value,
                difference_description=d.difference_description,
            )
            for d in details_by_result.get(r.id, ())
        ]
        report_lines.append(
            ReportResultLine(
                result_id=r.id,
                record_key=r.record_key,
                classification=r.classification,
                difference_count=r.difference_count,
                row_numbers_a=list(r.row_numbers_a) if r.row_numbers_a is not None else None,
                row_numbers_b=list(r.row_numbers_b) if r.row_numbers_b is not None else None,
                details=det_lines,
                exception=exc_info,
            )
        )

    return ReportPayload(
        report_id=report_id,
        organization_id=org.id,
        organization_name=org.name,
        job_id=job.id,
        job_name=job.name,
        scenario=job.scenario,
        execution_date_iso=_iso_z(job.completed_at),
        generated_at_iso=_iso_z(now),
        generated_by_name=generator_name,
        rows_a=int(job.rows_a or 0),
        rows_b=int(job.rows_b or 0),
        result_count=int(job.result_count or 0),
        counts={
            "matched": int(job.matched_count),
            "mismatched": int(job.mismatched_count),
            "missing_in_a": int(job.missing_in_a_count),
            "missing_in_b": int(job.missing_in_b_count),
            "duplicate": int(job.duplicate_count),
            "invalid": int(job.invalid_count),
            "unprocessed": int(job.unprocessed_count),
        },
        success_rate=float(job.success_rate) if job.success_rate is not None else None,
        dataset_a_snapshot=_strip_storage_key(job.dataset_a_snapshot),
        dataset_b_snapshot=_strip_storage_key(job.dataset_b_snapshot),
        config_snapshot=_strip_storage_key(job.config_snapshot),
        results=report_lines,
    )


def _write_report_bytes_atomic(storage: LocalFileStorage, storage_key: str, content: bytes) -> None:
    target = storage.resolve_key(storage_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_bytes(content)
        tmp_path.replace(target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def create_report(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    job_id: int,
    fmt: ReportFormat,
    settings: Settings,
    session_factory: sessionmaker[Session],
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> ReportDetail:
    """Generate and persist a report synchronously from stored job results."""

    org_id = org_ctx.organization_id
    actor = org_ctx.principal.user

    job = db.execute(
        select(ReconciliationJob).where(
            ReconciliationJob.id == job_id,
            ReconciliationJob.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("Reconciliation job not found.", code=ErrorCode.NOT_FOUND)
    if job.status != JobStatus.COMPLETED.value:
        raise ConflictError(
            "Reports can be generated only for completed reconciliation jobs.",
            code=ErrorCode.REPORT_REQUIRES_COMPLETED_JOB,
            details=[{"field": "job_id", "message": "Choose a completed reconciliation job."}],
        )

    org = db.get(Organization, org_id)
    if org is None:
        raise NotFoundError("Organization not found.", code=ErrorCode.NOT_FOUND)

    now = clock()
    ts_compact = now.strftime("%Y%m%dT%H%M%SZ")
    download_filename = f"datasync-job-{job.id}-{ts_compact}.{fmt.value}"
    storage_key = f"reports/org-{org.id}/{uuid.uuid4().hex}.{fmt.value}"
    storage = LocalFileStorage(settings.data_dir)
    wrote_file = False

    try:
        # Allocate the real database primary key inside this uncommitted transaction
        # using a constraint-valid placeholder (ck_reports_ready_consistency allows
        # status='failed' with NULL file columns and a non-null error_message).
        # No other session observes this row before commit, and the exact assigned
        # report.id is embedded in the generated artifact before transitioning to 'ready'.
        report = Report(
            organization_id=org.id,
            job_id=job.id,
            format=fmt.value,
            status=ReportStatus.FAILED.value,
            storage_key=None,
            download_filename=download_filename,
            file_size_bytes=None,
            file_sha256=None,
            row_limit_applied=None,
            error_message="Report generation in progress.",
            generated_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(report)
        db.flush()

        payload = _gather_report_payload(
            db,
            report_id=report.id,
            org=org,
            job=job,
            generator_name=actor.full_name,
            now=now,
        )
        artifact = generate_report_bytes(
            payload,
            fmt,
            pdf_max_detail_rows=settings.report_pdf_max_detail_rows,
        )
        _write_report_bytes_atomic(storage, storage_key, artifact.content)
        wrote_file = True

        sha256_hex = hashlib.sha256(artifact.content).hexdigest()
        size_bytes = len(artifact.content)

        report.status = ReportStatus.READY.value
        report.storage_key = storage_key
        report.file_size_bytes = size_bytes
        report.file_sha256 = sha256_hex
        report.row_limit_applied = artifact.row_limit_applied
        report.error_message = None
        db.flush()

        record_audit_event(
            db,
            action="report.generated",
            summary=f"Generated {fmt.value.upper()} report '{download_filename}' for job #{job.id}.",
            organization_id=org.id,
            actor_user_id=actor.id,
            entity_type="report",
            entity_id=report.id,
            metadata={
                "job_id": job.id,
                "format": fmt.value,
                "file_size_bytes": size_bytes,
                "row_limit_applied": artifact.row_limit_applied,
            },
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        return _report_to_detail(report, org_name=org.name, job=job, generator_name=actor.full_name)
    except Exception as exc:
        db.rollback()
        if wrote_file:
            storage.delete_key_best_effort(storage_key)

        safe_err = f"Report generation failed ({type(exc).__name__})."[:1000]
        logger.error(
            "Report generation failed",
            extra={"job_id": job.id, "format": fmt.value, "error_type": type(exc).__name__},
        )
        try:
            with session_factory() as fail_db:
                failed_report = Report(
                    organization_id=org.id,
                    job_id=job.id,
                    format=fmt.value,
                    status=ReportStatus.FAILED.value,
                    storage_key=None,
                    download_filename=download_filename,
                    file_size_bytes=None,
                    file_sha256=None,
                    row_limit_applied=None,
                    error_message=safe_err,
                    generated_by_id=actor.id,
                    created_at=now,
                    updated_at=now,
                )
                fail_db.add(failed_report)
                fail_db.flush()
                record_audit_event(
                    fail_db,
                    action="report.generation_failed",
                    summary=f"Failed to generate {fmt.value.upper()} report for job #{job.id}.",
                    organization_id=org.id,
                    actor_user_id=actor.id,
                    entity_type="report",
                    entity_id=failed_report.id,
                    metadata={"job_id": job.id, "format": fmt.value, "reason_code": type(exc).__name__},
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
                fail_db.commit()
        except Exception as log_exc:
            logger.error(
                "Could not persist failed report metadata",
                extra={"job_id": job.id, "error_type": type(log_exc).__name__},
            )
        raise AppError(
            "The report could not be generated. A failed attempt was recorded.",
            code=ErrorCode.REPORT_GENERATION_FAILED,
            status_code=500,
        ) from exc


def list_reports(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    date_from: date | None = None,
    date_to: date | None = None,
    job_status: JobStatus | None = None,
    fmt: ReportFormat | None = None,
    status_filter: ReportStatus | None = None,
    job_id: int | None = None,
    sort_by: str = "created_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[ReportDetail]:
    """List reports scoped strictly to the active organization."""

    order_clause = resolve_sort_column(
        sort_by,
        allowlist=REPORT_SORT_ALLOWLIST,
        default_key="created_at",
        sort_order=sort_order,
    )
    stmt = (
        select(Report, Organization.name, ReconciliationJob, User.full_name)
        .join(Organization, Organization.id == Report.organization_id)
        .join(ReconciliationJob, ReconciliationJob.id == Report.job_id)
        .join(User, User.id == Report.generated_by_id)
        .where(Report.organization_id == org_ctx.organization_id)
    )
    if date_from is not None:
        stmt = stmt.where(Report.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        stmt = stmt.where(Report.created_at <= datetime.combine(date_to, time.max))
    if job_status is not None:
        stmt = stmt.where(ReconciliationJob.status == job_status.value)
    if fmt is not None:
        stmt = stmt.where(Report.format == fmt.value)
    if status_filter is not None:
        stmt = stmt.where(Report.status == status_filter.value)
    if job_id is not None:
        stmt = stmt.where(Report.job_id == job_id)

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, Report.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [
        _report_to_detail(report, org_name=org_name, job=job, generator_name=gen_name)
        for report, org_name, job, gen_name in rows
    ]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def get_report_detail(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    report_id: int,
) -> ReportDetail:
    row = db.execute(
        select(Report, Organization.name, ReconciliationJob, User.full_name)
        .join(Organization, Organization.id == Report.organization_id)
        .join(ReconciliationJob, ReconciliationJob.id == Report.job_id)
        .join(User, User.id == Report.generated_by_id)
        .where(Report.id == report_id, Report.organization_id == org_ctx.organization_id)
    ).first()
    if row is None:
        raise NotFoundError("Report not found.", code=ErrorCode.NOT_FOUND)
    report, org_name, job, gen_name = row
    return _report_to_detail(report, org_name=org_name, job=job, generator_name=gen_name)


def prepare_report_download(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    report_id: int,
    settings: Settings,
    session_factory: sessionmaker[Session],
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> tuple[Path, str, str, int]:
    """Validate report ownership/availability, audit download, and return stream target."""

    report = db.execute(
        select(Report).where(
            Report.id == report_id,
            Report.organization_id == org_ctx.organization_id,
        )
    ).scalar_one_or_none()
    if report is None:
        raise NotFoundError("Report not found.", code=ErrorCode.NOT_FOUND)
    if report.status != ReportStatus.READY.value or not report.storage_key:
        raise ConflictError(
            "Report file is not available for download.",
            code=ErrorCode.REPORT_NOT_AVAILABLE,
        )

    storage = LocalFileStorage(settings.data_dir)
    path = storage.resolve_key(report.storage_key)
    if not path.is_file():
        record_standalone_audit_event(
            session_factory,
            action="report.download_failed",
            summary=f"Report #{report.id} file missing on download attempt.",
            organization_id=org_ctx.organization_id,
            actor_user_id=org_ctx.principal.user.id,
            entity_type="report",
            entity_id=report.id,
            metadata={"job_id": report.job_id, "reason_code": "report_file_missing"},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        raise AppError(
            "The stored report file is no longer available.",
            code=ErrorCode.REPORT_FILE_MISSING,
            status_code=410,
        )

    content_type = CONTENT_TYPES[ReportFormat(report.format)]
    file_size = path.stat().st_size
    record_audit_event(
        db,
        action="report.downloaded",
        summary=f"Downloaded report '{report.download_filename}'.",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="report",
        entity_id=report.id,
        metadata={
            "job_id": report.job_id,
            "format": report.format,
            "download_filename": report.download_filename,
        },
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return path, content_type, report.download_filename, file_size
