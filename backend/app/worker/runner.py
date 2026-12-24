"""Reconciliation worker execution loop (separate process from FastAPI)."""

from __future__ import annotations

import logging
import signal
import threading

from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.engine import reconcile
from app.engine.types import EngineConfigError
from app.models.identity import User
from app.models.reconciliation import ReconciliationJob
from app.processing.storage import LocalFileStorage
from app.processing.tabular import TabularLimits, inspect_header, iter_rows
from app.services.notification_service import notify_reconciliation_outcome
from app.worker.queue import (
    ClaimedJob,
    PermanentJobError,
    claim_next_due_job,
    finalize_job_failure,
    finalize_job_success,
    generate_worker_id,
    heartbeat_job,
    recover_stale_jobs,
)

logger = logging.getLogger(__name__)


def _load_snapshot_rows(
    storage: LocalFileStorage,
    snapshot: dict,
    limits: TabularLimits,
    *,
    label: str,
) -> list[dict[str, str | None]]:
    storage_key = snapshot.get("storage_key")
    file_format = snapshot.get("file_format")
    if not storage_key or file_format not in {"csv", "xlsx"}:
        raise PermanentJobError(
            "invalid_dataset_snapshot",
            f"Reconciliation failed because {label} snapshot metadata is incomplete.",
        )

    path = storage.resolve_key(str(storage_key))
    if not path.is_file():
        raise FileNotFoundError(f"{label} evidence file is missing.")

    header = inspect_header(path, str(file_format), limits)
    cols = header.columns
    rows: list[dict[str, str | None]] = []
    for raw_values in iter_rows(path, header, limits):
        rows.append(dict(zip(cols, raw_values, strict=True)))
    return rows


def _notify_terminal_job(
    session_factory: sessionmaker[Session],
    *,
    job_id: int,
    settings: Settings,
    succeeded: bool,
    clock: Clock,
) -> None:
    """Best-effort post-commit notification once a job reaches a terminal state."""

    try:
        with session_factory() as db:
            job = db.get(ReconciliationJob, job_id)
            if job is None:
                return
            creator = db.get(User, job.created_by_id)
            if creator is None:
                return
            org_id = job.organization_id
            job_name = job.name
            summary = (
                f"Results: {job.result_count} groups ({job.matched_count} matched)."
                if succeeded
                else (job.error_message or "The job terminated before completing.")
            )
            uid, email, full_name = creator.id, creator.email, creator.full_name
        notify_reconciliation_outcome(
            session_factory,
            settings=settings,
            organization_id=org_id,
            recipient_user_id=uid,
            recipient_email=email,
            recipient_name=full_name,
            job_id=job_id,
            job_name=job_name,
            succeeded=succeeded,
            summary_text=summary,
            clock=clock,
        )
    except Exception as exc:
        logger.warning(
            "Post-job notification dispatch failed",
            extra={"job_id": job_id, "error_type": type(exc).__name__},
        )


def process_claimed_job(
    session_factory: sessionmaker[Session],
    *,
    claimed: ClaimedJob,
    settings: Settings,
    clock: Clock = utcnow,
) -> str:
    """Parse immutable snapshot files, invoke pure engine, and finalize atomically."""

    limits = TabularLimits(
        max_rows=settings.max_dataset_rows,
        max_columns=settings.max_dataset_columns,
        max_cell_length=settings.max_cell_length,
        xlsx_max_uncompressed_bytes=settings.xlsx_max_uncompressed_bytes,
    )
    storage = LocalFileStorage(settings.data_dir)

    try:
        rows_a = _load_snapshot_rows(storage, claimed.dataset_a_snapshot, limits, label="Dataset A")
        rows_b = _load_snapshot_rows(storage, claimed.dataset_b_snapshot, limits, label="Dataset B")
        heartbeat_job(
            session_factory,
            job_id=claimed.id,
            worker_id=claimed.worker_id,
            attempt_number=claimed.attempt_number,
            now=clock(),
        )
        config = claimed.config_snapshot
        if config.get("schema_version") != 1:
            raise EngineConfigError("Unsupported config snapshot schema_version.")

        outcome = reconcile(rows_a, rows_b, config)
        committed = finalize_job_success(
            session_factory,
            claimed=claimed,
            outcome=outcome,
            now=clock(),
        )
        if committed:
            _notify_terminal_job(
                session_factory,
                job_id=claimed.id,
                settings=settings,
                succeeded=True,
                clock=clock,
            )
        return "completed" if committed else "ownership_lost"
    except Exception as exc:
        logger.warning(
            "Reconciliation attempt failed",
            extra={
                "job_id": claimed.id,
                "attempt": claimed.attempt_number,
                "error_type": type(exc).__name__,
            },
        )
        status = finalize_job_failure(
            session_factory,
            claimed=claimed,
            exc=exc,
            max_retries=settings.worker_max_retries,
            backoff_base_seconds=settings.worker_retry_backoff_base_seconds,
            now=clock(),
        )
        if status == "failed":
            _notify_terminal_job(
                session_factory,
                job_id=claimed.id,
                settings=settings,
                succeeded=False,
                clock=clock,
            )
        return status or "ownership_lost"


def run_once(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    worker_id: str | None = None,
    clock: Clock = utcnow,
) -> str | None:
    """Run one stale-recovery pass and process at most one due queued job."""

    now = clock()
    recover_stale_jobs(
        session_factory,
        stale_after_seconds=settings.worker_stale_after_seconds,
        max_retries=settings.worker_max_retries,
        backoff_base_seconds=settings.worker_retry_backoff_base_seconds,
        now=now,
    )
    wid = worker_id or generate_worker_id()
    claimed = claim_next_due_job(session_factory, worker_id=wid, now=now)
    if claimed is None:
        return None
    return process_claimed_job(
        session_factory,
        claimed=claimed,
        settings=settings,
        clock=clock,
    )


class WorkerRunner:
    """Polling worker loop with graceful shutdown via SIGINT/SIGTERM."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.worker_id = generate_worker_id()
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def install_signal_handlers(self) -> None:
        def _handle(signum, _frame):
            logger.info("Worker received shutdown signal", extra={"signal": signum})
            self.stop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _handle)
            except ValueError:
                # Non-main thread cannot install signal handlers.
                pass

    def run_forever(self) -> None:
        logger.info("Reconciliation worker started", extra={"worker_id": self.worker_id})
        while not self._stop_event.is_set():
            outcome = run_once(
                self.session_factory,
                settings=self.settings,
                worker_id=self.worker_id,
            )
            if outcome is None:
                self._stop_event.wait(self.settings.worker_poll_interval_seconds)
        logger.info("Reconciliation worker stopped", extra={"worker_id": self.worker_id})
