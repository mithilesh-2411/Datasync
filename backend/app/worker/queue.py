"""Durable job queue claiming, stale recovery, D6 retries, and atomic finalization."""

from __future__ import annotations

import logging
import os
import secrets
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import DisconnectionError, OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session, sessionmaker

from app.core.enums import (
    AttemptStatus,
    ExceptionHistoryAction,
    ExceptionStatus,
    JobStatus,
)
from app.engine.types import EngineConfigError, Outcome
from app.models.exceptions import ExceptionHistory, ExceptionRecord
from app.models.reconciliation import (
    ReconciliationAttempt,
    ReconciliationDetail,
    ReconciliationJob,
    ReconciliationResult,
)
from app.processing.storage import StoragePathError
from app.processing.tabular import DatasetValidationError
from app.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)

# Classification → exception category (§3.1 of 03-data-model.md).
CLASSIFICATION_TO_EXCEPTION_CATEGORY: dict[str, str] = {
    "mismatched": "field_mismatch",
    "missing_in_a": "missing_in_a",
    "missing_in_b": "missing_in_b",
    "duplicate": "duplicate_key",
    "invalid": "invalid_data",
    "unprocessed": "unprocessed",
}

_EXCEPTION_TITLE_PREFIX: dict[str, str] = {
    "mismatched": "Field mismatch",
    "missing_in_a": "Missing in Dataset A",
    "missing_in_b": "Missing in Dataset B",
    "duplicate": "Duplicate key",
    "invalid": "Invalid record",
    "unprocessed": "Unprocessed record",
}

BATCH_SIZE = 500


class TransientJobError(Exception):
    """Explicitly classified recoverable infrastructure error eligible for D6 retry."""

    def __init__(self, reason_code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.reason_code = reason_code
        self.safe_message = safe_message


class PermanentJobError(Exception):
    """Explicitly classified terminal error that must never be retried."""

    def __init__(self, reason_code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.reason_code = reason_code
        self.safe_message = safe_message


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: int
    organization_id: int
    name: str
    worker_id: str
    attempt_number: int
    config_snapshot: dict[str, Any]
    dataset_a_snapshot: dict[str, Any]
    dataset_b_snapshot: dict[str, Any]


@dataclass(frozen=True, slots=True)
class FailureClassification:
    is_transient: bool
    reason_code: str
    safe_message: str


def generate_worker_id() -> str:
    """Return a unique worker identifier (hostname + pid + random suffix)."""

    host = socket.gethostname()[:40] or "worker"
    return f"{host}-{os.getpid()}-{secrets.token_hex(4)}"


def backoff_delay_seconds(retry_number: int, base_seconds: int = 60) -> int:
    """Deterministic exponential backoff for retry ``n`` (1..3): base * 2^(n-1)."""

    if retry_number < 1:
        raise ValueError("retry_number must be >= 1.")
    return int(base_seconds * (2 ** (retry_number - 1)))


def classify_failure(exc: Exception) -> FailureClassification:
    """Classify worker exceptions per AMD-001 (unknown exceptions are permanent)."""

    if isinstance(exc, TransientJobError):
        return FailureClassification(True, exc.reason_code[:60], exc.safe_message[:1000])
    if isinstance(exc, PermanentJobError):
        return FailureClassification(False, exc.reason_code[:60], exc.safe_message[:1000])
    if isinstance(exc, (OperationalError, DisconnectionError, SQLAlchemyTimeoutError)):
        return FailureClassification(
            True,
            "db_operational_error",
            "Temporary database error occurred while processing the reconciliation job.",
        )
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return FailureClassification(
            True,
            "io_temporary_error",
            "Temporary storage or network error occurred while reading dataset evidence.",
        )
    if isinstance(exc, FileNotFoundError):
        return FailureClassification(
            False,
            "dataset_file_missing",
            "Reconciliation failed because a source dataset file is missing.",
        )
    if isinstance(exc, StoragePathError):
        return FailureClassification(
            False,
            "invalid_storage_key",
            "Reconciliation failed because dataset storage metadata is invalid.",
        )
    if isinstance(exc, EngineConfigError):
        return FailureClassification(
            False,
            "invalid_config",
            "Reconciliation failed permanently because the mapping configuration snapshot is invalid.",
        )
    if isinstance(exc, DatasetValidationError):
        return FailureClassification(
            False,
            "dataset_parse_error",
            "Reconciliation failed permanently because a source dataset file could not be parsed.",
        )
    if isinstance(exc, AssertionError):
        return FailureClassification(
            False,
            "engine_invariant_error",
            "Reconciliation failed permanently due to an internal consistency check failure.",
        )
    return FailureClassification(
        False,
        "unexpected_error",
        "Reconciliation failed permanently due to an unexpected processing error.",
    )


def _exception_title(classification: str, record_key: str | None) -> str:
    prefix = _EXCEPTION_TITLE_PREFIX.get(classification, "Exception")
    suffix = record_key if record_key else "No usable key"
    return f"{prefix}: {suffix}"[:255]


def claim_next_due_job(
    session_factory: sessionmaker[Session],
    *,
    worker_id: str,
    now: datetime,
) -> ClaimedJob | None:
    """Atomically claim one due ``queued`` job using ``FOR UPDATE SKIP LOCKED``."""

    with session_factory() as db:
        try:
            stmt = (
                select(ReconciliationJob)
                .where(
                    ReconciliationJob.status == JobStatus.QUEUED.value,
                    ReconciliationJob.next_attempt_at.is_not(None),
                    ReconciliationJob.next_attempt_at <= now,
                )
                .order_by(ReconciliationJob.next_attempt_at.asc(), ReconciliationJob.id.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = db.execute(stmt).scalar_one_or_none()
            if job is None:
                return None

            job.status = JobStatus.RUNNING.value
            job.worker_id = worker_id
            job.started_at = now
            job.heartbeat_at = now
            job.next_attempt_at = None
            job.failed_at = None
            job.error_message = None
            job.attempt_count = job.attempt_count + 1
            job.updated_at = now

            attempt_number = job.attempt_count
            db.add(
                ReconciliationAttempt(
                    organization_id=job.organization_id,
                    job_id=job.id,
                    attempt_number=attempt_number,
                    worker_id=worker_id,
                    status=AttemptStatus.RUNNING.value,
                    started_at=now,
                    heartbeat_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            record_audit_event(
                db,
                action="reconciliation.started",
                summary=f"Started reconciliation job '{job.name}' (attempt {attempt_number}).",
                organization_id=job.organization_id,
                actor_user_id=None,
                entity_type="reconciliation_job",
                entity_id=job.id,
                metadata={"worker_id": worker_id, "attempt": attempt_number},
                request_id=None,
            )
            db.commit()
            return ClaimedJob(
                id=job.id,
                organization_id=job.organization_id,
                name=job.name,
                worker_id=worker_id,
                attempt_number=attempt_number,
                config_snapshot=dict(job.config_snapshot or {}),
                dataset_a_snapshot=dict(job.dataset_a_snapshot or {}),
                dataset_b_snapshot=dict(job.dataset_b_snapshot or {}),
            )
        except Exception:
            db.rollback()
            raise


def heartbeat_job(
    session_factory: sessionmaker[Session],
    *,
    job_id: int,
    worker_id: str,
    attempt_number: int,
    now: datetime,
) -> bool:
    """Update heartbeat timestamps while still owning the claimed attempt."""

    with session_factory() as db:
        job = db.execute(
            select(ReconciliationJob)
            .where(ReconciliationJob.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or job.status != JobStatus.RUNNING.value
            or job.worker_id != worker_id
            or job.attempt_count != attempt_number
        ):
            return False

        job.heartbeat_at = now
        job.updated_at = now
        attempt = db.execute(
            select(ReconciliationAttempt).where(
                ReconciliationAttempt.job_id == job_id,
                ReconciliationAttempt.attempt_number == attempt_number,
            )
        ).scalar_one_or_none()
        if attempt is not None and attempt.status == AttemptStatus.RUNNING.value:
            attempt.heartbeat_at = now
            attempt.updated_at = now
        db.commit()
        return True


def _apply_retry_or_terminal_failure(
    db: Session,
    *,
    job: ReconciliationJob,
    attempt: ReconciliationAttempt | None,
    classification: FailureClassification,
    max_retries: int,
    backoff_base_seconds: int,
    now: datetime,
) -> str:
    """Transition job + attempt for a failure inside an already-locked transaction."""

    prev_worker = job.worker_id
    attempt_num = job.attempt_count
    effective_max_retries = min(3, max(0, max_retries))
    can_retry = classification.is_transient and job.retry_count < effective_max_retries

    if attempt is not None and attempt.status == AttemptStatus.RUNNING.value:
        attempt.finished_at = now
        attempt.heartbeat_at = max(attempt.heartbeat_at, now)
        attempt.failure_reason_code = classification.reason_code
        attempt.failure_message = classification.safe_message
        attempt.updated_at = now

    if can_retry:
        next_retry = job.retry_count + 1
        delay = backoff_delay_seconds(next_retry, backoff_base_seconds)
        due_at = now + timedelta(seconds=delay)

        if attempt is not None and attempt.status == AttemptStatus.RUNNING.value:
            attempt.status = AttemptStatus.FAILED_TRANSIENT.value
            attempt.retry_delay_seconds = delay
            attempt.next_attempt_at = due_at

        job.retry_count = next_retry
        job.status = JobStatus.QUEUED.value
        job.next_attempt_at = due_at
        job.worker_id = None
        job.started_at = None
        job.heartbeat_at = None
        job.failed_at = None
        job.error_message = None
        job.updated_at = now

        record_audit_event(
            db,
            action="reconciliation.retry_scheduled",
            summary=f"Scheduled retry {next_retry} for job '{job.name}' in {delay}s.",
            organization_id=job.organization_id,
            actor_user_id=None,
            entity_type="reconciliation_job",
            entity_id=job.id,
            metadata={
                "attempt": attempt_num,
                "previous_worker_id": prev_worker,
                "failure_type": "transient",
                "reason_code": classification.reason_code,
                "retry_count": next_retry,
                "delay_seconds": delay,
                "next_attempt_at": due_at.isoformat() + "Z",
            },
            request_id=None,
        )
        return "retry_scheduled"

    # Terminal failure (permanent, or transient with retries exhausted).
    if attempt is not None and attempt.status == AttemptStatus.RUNNING.value:
        attempt.status = (
            AttemptStatus.FAILED_TRANSIENT.value
            if classification.is_transient
            else AttemptStatus.FAILED_PERMANENT.value
        )
        attempt.retry_delay_seconds = None
        attempt.next_attempt_at = None

    job.status = JobStatus.FAILED.value
    job.failed_at = now
    job.heartbeat_at = now
    job.next_attempt_at = None
    job.worker_id = None
    job.error_message = classification.safe_message
    job.updated_at = now

    record_audit_event(
        db,
        action="reconciliation.failed",
        summary=f"Reconciliation job '{job.name}' failed permanently ({classification.reason_code}).",
        organization_id=job.organization_id,
        actor_user_id=None,
        entity_type="reconciliation_job",
        entity_id=job.id,
        metadata={
            "worker_id": prev_worker,
            "attempt": attempt_num,
            "failure_type": "transient_exhausted" if classification.is_transient else "permanent",
            "reason_code": classification.reason_code,
            "retry_count": job.retry_count,
        },
        request_id=None,
    )
    return "failed"


def recover_stale_jobs(
    session_factory: sessionmaker[Session],
    *,
    stale_after_seconds: int,
    max_retries: int,
    backoff_base_seconds: int,
    now: datetime,
) -> int:
    """Reclaim abandoned ``running`` jobs whose heartbeat expired."""

    cutoff = now - timedelta(seconds=stale_after_seconds)
    with session_factory() as db:
        candidate_ids = list(
            db.execute(
                select(ReconciliationJob.id).where(
                    ReconciliationJob.status == JobStatus.RUNNING.value,
                    ReconciliationJob.heartbeat_at.is_not(None),
                    ReconciliationJob.heartbeat_at < cutoff,
                )
            ).scalars().all()
        )

    recovered = 0
    for job_id in candidate_ids:
        with session_factory() as db:
            job = db.execute(
                select(ReconciliationJob)
                .where(ReconciliationJob.id == job_id)
                .with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if (
                job is None
                or job.status != JobStatus.RUNNING.value
                or job.heartbeat_at is None
                or job.heartbeat_at >= cutoff
            ):
                continue

            attempt = db.execute(
                select(ReconciliationAttempt).where(
                    ReconciliationAttempt.job_id == job.id,
                    ReconciliationAttempt.attempt_number == job.attempt_count,
                )
            ).scalar_one_or_none()

            _apply_retry_or_terminal_failure(
                db,
                job=job,
                attempt=attempt,
                classification=FailureClassification(
                    is_transient=True,
                    reason_code="worker_stale",
                    safe_message="Worker lease expired; attempt recovered as stale.",
                ),
                max_retries=max_retries,
                backoff_base_seconds=backoff_base_seconds,
                now=now,
            )
            db.commit()
            recovered += 1
    return recovered


def finalize_job_success(
    session_factory: sessionmaker[Session],
    *,
    claimed: ClaimedJob,
    outcome: Outcome,
    now: datetime,
) -> bool:
    """Persist results, details, exceptions, history, attempt & job completion atomically."""

    with session_factory() as db:
        try:
            job = db.execute(
                select(ReconciliationJob)
                .where(ReconciliationJob.id == claimed.id)
                .with_for_update()
            ).scalar_one_or_none()

            # Ownership + attempt guard prevents stale workers from committing twice.
            if (
                job is None
                or job.status != JobStatus.RUNNING.value
                or job.worker_id != claimed.worker_id
                or job.attempt_count != claimed.attempt_number
            ):
                db.rollback()
                logger.warning(
                    "Skipping finalization due to lost job ownership",
                    extra={"job_id": claimed.id, "worker_id": claimed.worker_id},
                )
                return False

            # Bulk insert results in bounded batches and wire child records.
            results = outcome.results
            for start in range(0, len(results), BATCH_SIZE):
                chunk = results[start : start + BATCH_SIZE]
                orm_results: list[ReconciliationResult] = []
                for res in chunk:
                    orm_res = ReconciliationResult(
                        organization_id=job.organization_id,
                        job_id=job.id,
                        record_key=res.record_key,
                        record_key_hash=res.record_key_hash,
                        classification=res.classification,
                        difference_count=res.difference_count,
                        row_numbers_a=list(res.row_numbers_a) if res.row_numbers_a is not None else None,
                        row_numbers_b=list(res.row_numbers_b) if res.row_numbers_b is not None else None,
                        created_at=now,
                    )
                    db.add(orm_res)
                    orm_results.append(orm_res)
                db.flush()

                orm_exceptions: list[ExceptionRecord] = []
                for res, orm_res in zip(chunk, orm_results, strict=True):
                    for d in res.details:
                        db.add(
                            ReconciliationDetail(
                                organization_id=job.organization_id,
                                result_id=orm_res.id,
                                field_name=d.field_name,
                                detail_type=d.detail_type,
                                dataset_a_value=d.dataset_a_value,
                                dataset_b_value=d.dataset_b_value,
                                difference_description=d.difference_description[:1000],
                                created_at=now,
                            )
                        )
                    category = CLASSIFICATION_TO_EXCEPTION_CATEGORY.get(res.classification)
                    if category is not None:
                        exc_row = ExceptionRecord(
                            organization_id=job.organization_id,
                            job_id=job.id,
                            result_id=orm_res.id,
                            category=category,
                            status=ExceptionStatus.OPEN.value,
                            title=_exception_title(res.classification, res.record_key),
                            assignee_id=None,
                            created_at=now,
                            updated_at=now,
                        )
                        db.add(exc_row)
                        orm_exceptions.append(exc_row)
                if orm_exceptions:
                    db.flush()
                    for exc_row in orm_exceptions:
                        db.add(
                            ExceptionHistory(
                                organization_id=job.organization_id,
                                exception_id=exc_row.id,
                                actor_id=None,
                                action=ExceptionHistoryAction.CREATED.value,
                                from_value=None,
                                to_value=ExceptionStatus.OPEN.value,
                                note=None,
                                created_at=now,
                            )
                        )

            attempt = db.execute(
                select(ReconciliationAttempt).where(
                    ReconciliationAttempt.job_id == job.id,
                    ReconciliationAttempt.attempt_number == claimed.attempt_number,
                )
            ).scalar_one_or_none()
            if attempt is not None:
                attempt.status = AttemptStatus.COMPLETED.value
                attempt.heartbeat_at = max(attempt.heartbeat_at, now)
                attempt.finished_at = now
                attempt.updated_at = now

            stats = outcome.stats
            job.status = JobStatus.COMPLETED.value
            job.rows_a = outcome.rows_a
            job.rows_b = outcome.rows_b
            job.result_count = stats.result_count
            job.matched_count = stats.matched_count
            job.mismatched_count = stats.mismatched_count
            job.missing_in_a_count = stats.missing_in_a_count
            job.missing_in_b_count = stats.missing_in_b_count
            job.duplicate_count = stats.duplicate_count
            job.invalid_count = stats.invalid_count
            job.unprocessed_count = stats.unprocessed_count
            job.success_rate = stats.success_rate
            job.completed_at = now
            job.heartbeat_at = now
            job.next_attempt_at = None
            job.worker_id = None
            job.updated_at = now

            record_audit_event(
                db,
                action="reconciliation.completed",
                summary=f"Completed reconciliation job '{job.name}' ({stats.result_count} results).",
                organization_id=job.organization_id,
                actor_user_id=None,
                entity_type="reconciliation_job",
                entity_id=job.id,
                metadata={
                    "worker_id": claimed.worker_id,
                    "attempt": claimed.attempt_number,
                    "result_count": stats.result_count,
                    "matched_count": stats.matched_count,
                },
                request_id=None,
            )
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise


def finalize_job_failure(
    session_factory: sessionmaker[Session],
    *,
    claimed: ClaimedJob,
    exc: Exception,
    max_retries: int,
    backoff_base_seconds: int,
    now: datetime,
) -> str | None:
    """Record a failure or scheduled retry under the ownership-plus-attempt guard."""

    classification = classify_failure(exc)
    with session_factory() as db:
        job = db.execute(
            select(ReconciliationJob)
            .where(ReconciliationJob.id == claimed.id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or job.status != JobStatus.RUNNING.value
            or job.worker_id != claimed.worker_id
            or job.attempt_count != claimed.attempt_number
        ):
            db.rollback()
            return None

        attempt = db.execute(
            select(ReconciliationAttempt).where(
                ReconciliationAttempt.job_id == job.id,
                ReconciliationAttempt.attempt_number == claimed.attempt_number,
            )
        ).scalar_one_or_none()

        outcome = _apply_retry_or_terminal_failure(
            db,
            job=job,
            attempt=attempt,
            classification=classification,
            max_retries=max_retries,
            backoff_base_seconds=backoff_base_seconds,
            now=now,
        )
        db.commit()
        return outcome
