"""Valid-row factories for schema tests.

Every factory adds the object to the session and flushes so primary keys and
database defaults/checks run. Tests that assert rejection of invalid data pass
invalid field values deliberately (or mutate a valid row) and expect
``IntegrityError`` at ``flush``.
"""

from __future__ import annotations

import hashlib
import itertools
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import (
    AuditLog,
    ColumnMapping,
    ColumnMappingField,
    Dataset,
    DatasetColumn,
    ExceptionComment,
    ExceptionHistory,
    ExceptionRecord,
    NotificationLog,
    Organization,
    OrganizationMember,
    RateLimitCounter,
    ReconciliationAttempt,
    ReconciliationDetail,
    ReconciliationJob,
    ReconciliationResult,
    Report,
    RevokedToken,
    User,
)

_UNSET = object()
_sequence = itertools.count(1)


def _unique(prefix: str) -> str:
    return f"{prefix}-{next(_sequence)}"


def make_user(
    db: Session,
    *,
    email: str | None = None,
    password_hash: str | None = None,
    full_name: str | None = None,
    system_role: str = "user",
    is_active: bool = True,
    token_version: int = 0,
    last_login_at: datetime | None = None,
) -> User:
    user = User(
        email=email or f"user-{next(_sequence)}@example.test",
        password_hash=password_hash or "$argon2id$v=19$m=65536,t=3,p=4$dummy$dummy",
        full_name=full_name or "Test User",
        system_role=system_role,
        is_active=is_active,
        token_version=token_version,
        last_login_at=last_login_at,
    )
    db.add(user)
    db.flush()
    return user


def make_org(
    db: Session,
    creator: User,
    *,
    name: str | None = None,
    slug: str | None = None,
    description: str | None = None,
) -> Organization:
    org = Organization(
        name=name or f"Organization {next(_sequence)}",
        slug=slug or _unique("org"),
        description=description,
        created_by_id=creator.id,
    )
    db.add(org)
    db.flush()
    return org


def make_membership(
    db: Session, org: Organization, user: User, *, role: str = "administrator"
) -> OrganizationMember:
    membership = OrganizationMember(
        organization_id=org.id, user_id=user.id, role=role
    )
    db.add(membership)
    db.flush()
    return membership


def make_dataset(
    db: Session,
    org: Organization,
    uploader: User,
    *,
    name: str | None = None,
    description: str | None = None,
    original_filename: str | None = None,
    storage_key: str | None = None,
    file_format: str = "csv",
    mime_type: str | None = None,
    file_size_bytes: int = 1024,
    file_sha256: str | None = None,
    sheet_name: str | None = None,
    row_count: int = 1,
    column_count: int = 1,
    exact_duplicate_group_count: int = 0,
    exact_duplicate_row_count: int = 0,
    validation_summary: dict[str, Any] | None = None,
) -> Dataset:
    ext = file_format if isinstance(file_format, str) and file_format in ("csv", "xlsx") else "bin"
    key = storage_key or f"uploads/org_{org.id}/{uuid.uuid4().hex}.{ext}"
    if mime_type is None:
        mime_type = (
            "text/csv"
            if file_format == "csv"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    dataset = Dataset(
        organization_id=org.id,
        name=name or f"Dataset {next(_sequence)}",
        description=description,
        original_filename=original_filename or f"dataset-{next(_sequence)}.{ext}",
        storage_key=key,
        file_format=file_format,
        mime_type=mime_type,
        file_size_bytes=file_size_bytes,
        file_sha256=file_sha256 or hashlib.sha256(key.encode()).hexdigest(),
        sheet_name=sheet_name,
        row_count=row_count,
        column_count=column_count,
        exact_duplicate_group_count=exact_duplicate_group_count,
        exact_duplicate_row_count=exact_duplicate_row_count,
        validation_summary=validation_summary,
        uploaded_by_id=uploader.id,
    )
    db.add(dataset)
    db.flush()
    return dataset


def make_dataset_column(
    db: Session,
    dataset: Dataset,
    *,
    name: str | None = None,
    position: int | None = None,
    inferred_type: str = "string",
    empty_count: int = 0,
    distinct_count: int = 1,
    type_counts: dict[str, Any] | None = None,
    sample_values: list[str] | None = None,
) -> DatasetColumn:
    if position is None:
        position = int(
            db.scalar(
                select(func.coalesce(func.max(DatasetColumn.position), 0)).where(
                    DatasetColumn.dataset_id == dataset.id
                )
            )
            or 0
        ) + 1
    column = DatasetColumn(
        dataset_id=dataset.id,
        name=name or f"col_{next(_sequence)}",
        position=position,
        inferred_type=inferred_type,
        empty_count=empty_count,
        distinct_count=distinct_count,
        type_counts=type_counts if type_counts is not None else {"string": distinct_count},
        sample_values=sample_values if sample_values is not None else ["value"],
    )
    db.add(column)
    db.flush()
    return column


def make_mapping(
    db: Session,
    org: Organization,
    creator: User,
    *,
    name: str | None = None,
    description: str | None = None,
    scenario: str = "custom",
    fields: list[dict[str, Any]] | None = None,
) -> ColumnMapping:
    mapping = ColumnMapping(
        organization_id=org.id,
        name=name or f"Mapping {next(_sequence)}",
        description=description,
        scenario=scenario,
        created_by_id=creator.id,
    )
    db.add(mapping)
    db.flush()
    for index, field in enumerate(fields or [], start=1):
        make_mapping_field(db, mapping, position=field.get("position", index), **{
            key: value for key, value in field.items() if key != "position"
        })
    return mapping


def make_mapping_field(
    db: Session,
    mapping: ColumnMapping,
    *,
    dataset_a_column: str | None = None,
    dataset_b_column: str | None = None,
    is_key: bool = True,
    comparison_type: str = "string",
    normalize_case: bool = False,
    normalize_whitespace: bool = True,
    is_required: bool = False,
    numeric_tolerance: Any = None,
    date_formats: Any = None,
    position: int | None = None,
) -> ColumnMappingField:
    if position is None:
        position = int(
            db.scalar(
                select(func.coalesce(func.max(ColumnMappingField.position), 0)).where(
                    ColumnMappingField.mapping_id == mapping.id
                )
            )
            or 0
        ) + 1
    seq = next(_sequence)
    field = ColumnMappingField(
        mapping_id=mapping.id,
        dataset_a_column=dataset_a_column or f"column_{seq}",
        dataset_b_column=dataset_b_column or f"column_{seq}",
        is_key=is_key,
        comparison_type=comparison_type,
        normalize_case=normalize_case,
        normalize_whitespace=normalize_whitespace,
        is_required=is_required,
        numeric_tolerance=numeric_tolerance,
        date_formats=date_formats,
        position=position,
    )
    db.add(field)
    db.flush()
    return field


def make_job(
    db: Session,
    org: Organization,
    creator: User,
    dataset_a: Dataset,
    dataset_b: Dataset,
    mapping: ColumnMapping | None = None,
    *,
    name: str | None = None,
    scenario: str | None = None,
    status: str = "queued",
    next_attempt_at: Any = _UNSET,
    attempt_count: int = 0,
    retry_count: int = 0,
    worker_id: str | None = None,
    heartbeat_at: datetime | None = None,
    started_at: datetime | None = None,
    completed_at: datetime | None = None,
    failed_at: datetime | None = None,
    error_message: str | None = None,
    rows_a: int | None = None,
    rows_b: int | None = None,
    result_count: int | None = None,
    matched_count: int = 0,
    mismatched_count: int = 0,
    missing_in_a_count: int = 0,
    missing_in_b_count: int = 0,
    duplicate_count: int = 0,
    invalid_count: int = 0,
    unprocessed_count: int = 0,
    success_rate: Any = None,
    config_snapshot: dict[str, Any] | None = None,
    dataset_a_snapshot: dict[str, Any] | None = None,
    dataset_b_snapshot: dict[str, Any] | None = None,
) -> ReconciliationJob:
    if next_attempt_at is _UNSET:
        next_attempt_at = utcnow() if status == "queued" else None
    if scenario is None:
        scenario = mapping.scenario if mapping is not None else "custom"
    job = ReconciliationJob(
        organization_id=org.id,
        name=name or f"Job {next(_sequence)}",
        scenario=scenario,
        dataset_a_id=dataset_a.id,
        dataset_b_id=dataset_b.id,
        mapping_id=mapping.id if mapping is not None else None,
        created_by_id=creator.id,
        status=status,
        config_snapshot=config_snapshot if config_snapshot is not None else {"schema_version": 1},
        dataset_a_snapshot=(
            dataset_a_snapshot if dataset_a_snapshot is not None else {"id": dataset_a.id}
        ),
        dataset_b_snapshot=(
            dataset_b_snapshot if dataset_b_snapshot is not None else {"id": dataset_b.id}
        ),
        attempt_count=attempt_count,
        retry_count=retry_count,
        next_attempt_at=next_attempt_at,
        worker_id=worker_id,
        heartbeat_at=heartbeat_at,
        started_at=started_at,
        completed_at=completed_at,
        failed_at=failed_at,
        error_message=error_message,
        rows_a=rows_a,
        rows_b=rows_b,
        result_count=result_count,
        matched_count=matched_count,
        mismatched_count=mismatched_count,
        missing_in_a_count=missing_in_a_count,
        missing_in_b_count=missing_in_b_count,
        duplicate_count=duplicate_count,
        invalid_count=invalid_count,
        unprocessed_count=unprocessed_count,
        success_rate=success_rate,
    )
    db.add(job)
    db.flush()
    return job


def make_attempt(
    db: Session,
    job: ReconciliationJob,
    *,
    organization_id: int | None = None,
    attempt_number: int | None = None,
    worker_id: str | None = None,
    status: str = "running",
    started_at: datetime | None = None,
    heartbeat_at: datetime | None = None,
    finished_at: datetime | None = None,
    failure_reason_code: str | None = None,
    failure_message: str | None = None,
    retry_delay_seconds: int | None = None,
    next_attempt_at: datetime | None = None,
) -> ReconciliationAttempt:
    started = started_at or utcnow()
    attempt = ReconciliationAttempt(
        organization_id=organization_id or job.organization_id,
        job_id=job.id,
        attempt_number=attempt_number if attempt_number is not None else max(job.attempt_count, 1),
        worker_id=worker_id or f"worker-{next(_sequence)}",
        status=status,
        started_at=started,
        heartbeat_at=heartbeat_at or started,
        finished_at=finished_at,
        failure_reason_code=failure_reason_code,
        failure_message=failure_message,
        retry_delay_seconds=retry_delay_seconds,
        next_attempt_at=next_attempt_at,
    )
    db.add(attempt)
    db.flush()
    return attempt


def make_result(
    db: Session,
    job: ReconciliationJob,
    *,
    organization_id: int | None = None,
    record_key: Any = _UNSET,
    record_key_hash: Any = _UNSET,
    classification: str = "matched",
    difference_count: int = 0,
    row_numbers_a: list[int] | None = None,
    row_numbers_b: list[int] | None = None,
) -> ReconciliationResult:
    if record_key is _UNSET:
        record_key = f"key-{next(_sequence)}"
    if record_key_hash is _UNSET:
        record_key_hash = (
            None
            if record_key is None
            else hashlib.sha256(f"{job.id}:{record_key}".encode("utf-8")).hexdigest()
        )
    result = ReconciliationResult(
        organization_id=organization_id or job.organization_id,
        job_id=job.id,
        record_key=record_key,
        record_key_hash=record_key_hash,
        classification=classification,
        difference_count=difference_count,
        row_numbers_a=row_numbers_a,
        row_numbers_b=row_numbers_b,
    )
    db.add(result)
    db.flush()
    return result


def make_detail(
    db: Session,
    result: ReconciliationResult,
    *,
    organization_id: int | None = None,
    field_name: str | None = "amount",
    detail_type: str = "value_mismatch",
    dataset_a_value: str | None = "10.00",
    dataset_b_value: str | None = "12.00",
    difference_description: str = "B - A = 2.00",
) -> ReconciliationDetail:
    detail = ReconciliationDetail(
        organization_id=organization_id or result.organization_id,
        result_id=result.id,
        field_name=field_name,
        detail_type=detail_type,
        dataset_a_value=dataset_a_value,
        dataset_b_value=dataset_b_value,
        difference_description=difference_description,
    )
    db.add(detail)
    db.flush()
    return detail


def make_exception(
    db: Session,
    job: ReconciliationJob,
    result: ReconciliationResult,
    *,
    organization_id: int | None = None,
    category: str = "field_mismatch",
    status: str = "open",
    title: str | None = None,
    assignee_id: int | None = None,
    resolved_at: datetime | None = None,
    closed_at: datetime | None = None,
) -> ExceptionRecord:
    record = ExceptionRecord(
        organization_id=organization_id or job.organization_id,
        job_id=job.id,
        result_id=result.id,
        category=category,
        status=status,
        title=title or f"Exception for result {result.id}",
        assignee_id=assignee_id,
        resolved_at=resolved_at,
        closed_at=closed_at,
    )
    db.add(record)
    db.flush()
    return record


def make_comment(
    db: Session,
    exception_record: ExceptionRecord,
    author: User,
    *,
    body: str = "Investigating this difference.",
) -> ExceptionComment:
    comment = ExceptionComment(
        organization_id=exception_record.organization_id,
        exception_id=exception_record.id,
        author_id=author.id,
        body=body,
    )
    db.add(comment)
    db.flush()
    return comment


def make_history(
    db: Session,
    exception_record: ExceptionRecord,
    *,
    actor: User | None = None,
    action: str = "created",
    from_value: str | None = None,
    to_value: str | None = "open",
    note: str | None = None,
) -> ExceptionHistory:
    history = ExceptionHistory(
        organization_id=exception_record.organization_id,
        exception_id=exception_record.id,
        actor_id=actor.id if actor is not None else None,
        action=action,
        from_value=from_value,
        to_value=to_value,
        note=note,
    )
    db.add(history)
    db.flush()
    return history


def make_report(
    db: Session,
    org: Organization,
    job: ReconciliationJob,
    generator: User,
    *,
    format: str = "xlsx",
    status: str = "ready",
    storage_key: Any = _UNSET,
    download_filename: str | None = None,
    file_size_bytes: Any = _UNSET,
    file_sha256: Any = _UNSET,
    row_limit_applied: int | None = None,
    error_message: Any = _UNSET,
) -> Report:
    if status == "ready":
        if storage_key is _UNSET:
            storage_key = f"reports/org_{org.id}/{uuid.uuid4().hex}.{format}"
        if file_size_bytes is _UNSET:
            file_size_bytes = 1234
        if file_sha256 is _UNSET:
            file_sha256 = hashlib.sha256(str(storage_key).encode()).hexdigest()
        if error_message is _UNSET:
            error_message = None
    else:
        if storage_key is _UNSET:
            storage_key = None
        if file_size_bytes is _UNSET:
            file_size_bytes = None
        if file_sha256 is _UNSET:
            file_sha256 = None
        if error_message is _UNSET:
            error_message = "Report generation failed"
    report = Report(
        organization_id=org.id,
        job_id=job.id,
        format=format,
        status=status,
        storage_key=storage_key,
        download_filename=download_filename
        or f"datasync-job-{job.id}-{uuid.uuid4().hex[:8]}.{format}",
        file_size_bytes=file_size_bytes,
        file_sha256=file_sha256,
        row_limit_applied=row_limit_applied,
        error_message=error_message,
        generated_by_id=generator.id,
    )
    db.add(report)
    db.flush()
    return report


def make_audit(
    db: Session,
    *,
    org: Organization | None = None,
    actor: User | None = None,
    action: str = "test.event",
    entity_type: str | None = "reconciliation_job",
    entity_id: str | None = "1",
    summary: str = "Test audit event",
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = "127.0.0.1",
    user_agent: str | None = "pytest",
    request_id: str | None = "00000000-0000-0000-0000-000000000000",
) -> AuditLog:
    log = AuditLog(
        organization_id=org.id if org is not None else None,
        actor_user_id=actor.id if actor is not None else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        metadata_=metadata,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.add(log)
    db.flush()
    return log


def make_notification(
    db: Session,
    *,
    org: Organization | None = None,
    user: User | None = None,
    channel: str = "email",
    event_type: str = "reconciliation_completed",
    recipient_email: str = "recipient@example.test",
    subject: str = "Reconciliation completed",
    template: str = "reconciliation_completed",
    payload: dict[str, Any] | None = None,
    status: str = "queued",
    provider_message_id: str | None = None,
    error_message: str | None = None,
    sent_at: datetime | None = None,
) -> NotificationLog:
    log = NotificationLog(
        organization_id=org.id if org is not None else None,
        user_id=user.id if user is not None else None,
        channel=channel,
        event_type=event_type,
        recipient_email=recipient_email,
        subject=subject,
        template=template,
        payload=payload,
        status=status,
        provider_message_id=provider_message_id,
        error_message=error_message,
        sent_at=sent_at,
    )
    db.add(log)
    db.flush()
    return log


def make_revoked_token(
    db: Session,
    user: User,
    *,
    jti: str | None = None,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> RevokedToken:
    now = utcnow()
    token = RevokedToken(
        jti=jti or str(uuid.uuid4()),
        user_id=user.id,
        expires_at=expires_at or (now + timedelta(hours=1)),
        revoked_at=revoked_at or now,
    )
    db.add(token)
    db.flush()
    return token


def make_rate_limit_counter(
    db: Session,
    *,
    key_hash: str | None = None,
    bucket: str = "login_ip",
    window_start: datetime | None = None,
    attempt_count: int = 0,
) -> RateLimitCounter:
    counter = RateLimitCounter(
        key_hash=key_hash or hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
        bucket=bucket,
        window_start=window_start or utcnow(),
        attempt_count=attempt_count,
    )
    db.add(counter)
    db.flush()
    return counter


@dataclass
class FullStack:
    """One valid row for every table so FK and constraint tests can share setup."""

    user: User
    org: Organization
    membership: OrganizationMember
    dataset_a: Dataset
    dataset_b: Dataset
    column_a: DatasetColumn
    column_b: DatasetColumn
    mapping: ColumnMapping
    field: ColumnMappingField
    job: ReconciliationJob
    attempt: ReconciliationAttempt
    result: ReconciliationResult
    detail: ReconciliationDetail
    exception: ExceptionRecord
    comment: ExceptionComment
    history: ExceptionHistory
    report: Report
    audit: AuditLog
    notification: NotificationLog
    revoked_token: RevokedToken
    rate_limit: RateLimitCounter


def make_full_stack(db: Session) -> FullStack:
    """Create an internally consistent tenant stack across all business tables."""

    user = make_user(db)
    org = make_org(db, user)
    membership = make_membership(db, org, user)
    dataset_a = make_dataset(db, org, user)
    dataset_b = make_dataset(db, org, user)
    column_a = make_dataset_column(db, dataset_a)
    column_b = make_dataset_column(db, dataset_b)
    mapping = make_mapping(db, org, user, fields=[{"is_key": True}])
    field = make_mapping_field(
        db, mapping, is_key=False, comparison_type="number", numeric_tolerance=Decimal("0.01")
    )
    job = make_job(db, org, user, dataset_a, dataset_b, mapping)
    attempt = make_attempt(db, job)
    result = make_result(db, job)
    detail = make_detail(db, result)
    exception = make_exception(db, job, result, assignee_id=user.id)
    comment = make_comment(db, exception, user)
    history = make_history(db, exception, actor=user)
    report = make_report(db, org, job, user)
    audit = make_audit(db, org=org, actor=user, metadata={"job_id": job.id})
    notification = make_notification(
        db, org=org, user=user, payload={"job_id": job.id}
    )
    revoked_token = make_revoked_token(db, user)
    rate_limit = make_rate_limit_counter(db)
    return FullStack(
        user=user,
        org=org,
        membership=membership,
        dataset_a=dataset_a,
        dataset_b=dataset_b,
        column_a=column_a,
        column_b=column_b,
        mapping=mapping,
        field=field,
        job=job,
        attempt=attempt,
        result=result,
        detail=detail,
        exception=exception,
        comment=comment,
        history=history,
        report=report,
        audit=audit,
        notification=notification,
        revoked_token=revoked_token,
        rate_limit=rate_limit,
    )


@dataclass
class JobContext:

    user: User
    org: Organization
    dataset_a: Dataset
    dataset_b: Dataset
    mapping: ColumnMapping | None
    job: ReconciliationJob


def make_job_context(db: Session, *, with_mapping: bool = True) -> JobContext:
    user = make_user(db)
    org = make_org(db, user)
    make_membership(db, org, user)
    dataset_a = make_dataset(db, org, user)
    dataset_b = make_dataset(db, org, user)
    mapping = make_mapping(db, org, user) if with_mapping else None
    job = make_job(db, org, user, dataset_a, dataset_b, mapping)
    return JobContext(user, org, dataset_a, dataset_b, mapping, job)
