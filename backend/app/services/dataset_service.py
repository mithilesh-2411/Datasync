"""Dataset ingestion, metadata, preview, and guarded deletion service."""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, time
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.core.enums import FileFormat, InferredType, SortOrder
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    NotFoundError,
    PayloadTooLargeError,
    ValidationAppError,
)
from app.core.pagination import (
    Page,
    escape_like,
    normalize_search_query,
    resolve_sort_column,
)
from app.models.datasets import Dataset, DatasetColumn
from app.models.identity import User
from app.models.reconciliation import ReconciliationJob
from app.processing.profiling import profile_rows
from app.processing.storage import LocalFileStorage, StoragePathError
from app.processing.tabular import (
    DatasetValidationError,
    TabularLimits,
    detect_extension_format,
    inspect_header,
    iter_rows,
    read_preview_page,
)
from app.schemas.datasets import (
    DatasetColumnOut,
    DatasetDetail,
    DatasetPreviewResponse,
    DatasetSummary,
    DatasetUploaderSummary,
)
from app.services.audit_service import record_audit_event, record_standalone_audit_event

logger = logging.getLogger(__name__)

_UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB

DATASET_SORT_ALLOWLIST = {
    "created_at": Dataset.created_at,
    "name": Dataset.name,
    "row_count": Dataset.row_count,
    "file_size_bytes": Dataset.file_size_bytes,
}


def _limits_from_settings(settings: Settings) -> TabularLimits:
    return TabularLimits(
        max_rows=settings.max_dataset_rows,
        max_columns=settings.max_dataset_columns,
        max_cell_length=settings.max_cell_length,
        xlsx_max_uncompressed_bytes=settings.xlsx_max_uncompressed_bytes,
    )


def _safe_basename(raw_filename: str | None) -> str:
    """Strip any directory components from an uploaded client filename."""

    if not raw_filename:
        return "upload"
    cleaned = raw_filename.replace("\\", "/").split("/")[-1].strip()
    return (cleaned or "upload")[:255]


def _default_dataset_name(original_filename: str) -> str:
    stem = Path(original_filename).stem.strip()
    if len(stem) >= 2:
        return stem[:150]
    if stem:
        return f"{stem} dataset"[:150]
    return "Uploaded dataset"


def _validate_name_and_description(
    original_filename: str,
    raw_name: str | None,
    raw_description: str | None,
) -> tuple[str, str | None]:
    if raw_name is None or not raw_name.strip():
        name = _default_dataset_name(original_filename)
    else:
        name = raw_name.strip()
        if len(name) < 2 or len(name) > 150:
            raise ValidationAppError(
                "Request validation failed.",
                code=ErrorCode.VALIDATION_ERROR,
                details=[{"field": "name", "message": "Dataset name must be between 2 and 150 characters."}],
            )

    description: str | None = None
    if raw_description is not None:
        stripped = raw_description.strip()
        if len(stripped) > 500:
            raise ValidationAppError(
                "Request validation failed.",
                code=ErrorCode.VALIDATION_ERROR,
                details=[{"field": "description", "message": "Description must be at most 500 characters."}],
            )
        description = stripped or None
    return name, description


def _to_summary(dataset: Dataset, uploader_name: str) -> DatasetSummary:
    return DatasetSummary(
        id=dataset.id,
        name=dataset.name,
        description=dataset.description,
        original_filename=dataset.original_filename,
        file_format=FileFormat(dataset.file_format),
        mime_type=dataset.mime_type,
        file_size_bytes=dataset.file_size_bytes,
        file_sha256=dataset.file_sha256,
        sheet_name=dataset.sheet_name,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        exact_duplicate_group_count=dataset.exact_duplicate_group_count,
        exact_duplicate_row_count=dataset.exact_duplicate_row_count,
        uploaded_by=DatasetUploaderSummary(id=dataset.uploaded_by_id, full_name=uploader_name),
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
    )


def _to_detail(db: Session, dataset: Dataset) -> DatasetDetail:
    uploader = db.get(User, dataset.uploaded_by_id)
    uploader_name = uploader.full_name if uploader is not None else "Unknown"
    cols = db.execute(
        select(DatasetColumn)
        .where(DatasetColumn.dataset_id == dataset.id)
        .order_by(DatasetColumn.position.asc())
    ).scalars().all()
    summary = _to_summary(dataset, uploader_name)
    return DatasetDetail(
        **summary.model_dump(),
        columns=[
            DatasetColumnOut(
                name=col.name,
                position=col.position,
                inferred_type=InferredType(col.inferred_type),
                empty_count=col.empty_count,
                distinct_count=col.distinct_count,
                type_counts=dict(col.type_counts or {}),
                sample_values=list(col.sample_values or []),
            )
            for col in cols
        ],
        validation_summary=dataset.validation_summary,
    )


def _get_scoped_dataset(db: Session, org_id: int, dataset_id: int) -> Dataset:
    dataset = db.execute(
        select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if dataset is None:
        raise NotFoundError("Dataset not found.", code=ErrorCode.NOT_FOUND)
    return dataset


def _audit_rejection(
    session_factory: sessionmaker[Session] | None,
    *,
    org_ctx: OrganizationContext,
    filename: str,
    reason_code: str,
    summary_text: str,
    ip_address: str | None,
    user_agent: str | None,
    request_id: str | None,
) -> None:
    record_standalone_audit_event(
        session_factory,
        action="dataset.upload_rejected",
        summary=summary_text[:255],
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="dataset",
        entity_id=None,
        metadata={"filename": filename[:255], "reason_code": reason_code[:80]},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


async def upload_dataset(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    upload: UploadFile,
    raw_name: str | None,
    raw_description: str | None,
    settings: Settings,
    session_factory: sessionmaker[Session] | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> DatasetDetail:
    """Stream, validate, profile, atomically persist, and audit a dataset upload."""

    original_filename = _safe_basename(upload.filename)
    name, description = _validate_name_and_description(original_filename, raw_name, raw_description)

    try:
        file_format = detect_extension_format(original_filename)
    except DatasetValidationError as exc:
        _audit_rejection(
            session_factory,
            org_ctx=org_ctx,
            filename=original_filename,
            reason_code=exc.reason_code,
            summary_text=f"Rejected upload '{original_filename}': {exc.message}",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        raise ValidationAppError(
            "The uploaded file could not be accepted.",
            code=ErrorCode.DATASET_VALIDATION_FAILED,
            details=[{"field": exc.field, "message": exc.message}],
        ) from exc

    storage = LocalFileStorage(settings.data_dir)
    temp_path = storage.create_temp_path(suffix=f".{file_format}")
    max_bytes = settings.max_upload_size_bytes
    total_bytes = 0
    digest = hashlib.sha256()
    committed_key: str | None = None

    try:
        # 1. Stream multipart bytes to DATA_DIR/tmp while hashing and enforcing max size.
        with temp_path.open("wb") as out_fh:
            while True:
                chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise PayloadTooLargeError(
                        f"File exceeds the maximum upload size of {settings.max_upload_size_mb} MB.",
                        code=ErrorCode.PAYLOAD_TOO_LARGE,
                        details=[
                            {
                                "field": "file",
                                "message": f"Maximum allowed file size is {settings.max_upload_size_mb} MB.",
                            }
                        ],
                    )
                digest.update(chunk)
                out_fh.write(chunk)

        if total_bytes == 0:
            raise DatasetValidationError("empty_file", "The uploaded file is empty.")

        # 2. Validate magic bytes, archive safety, headers, rows, and profile columns.
        limits = _limits_from_settings(settings)
        header = inspect_header(temp_path, file_format, limits)
        profile = profile_rows(
            header.columns,
            iter_rows(temp_path, header, limits),
            notes=header.notes,
        )

        # 3. Atomically move validated file into uploads/org_<id>/<uuid>.<ext>.
        storage_key = storage.make_dataset_storage_key(org_ctx.organization_id, file_format)
        storage.commit_temp_file(temp_path, storage_key)
        committed_key = storage_key

        # 4. Persist dataset + columns + audit in a single DB transaction.
        now = clock()
        dataset = Dataset(
            organization_id=org_ctx.organization_id,
            name=name,
            description=description,
            original_filename=original_filename,
            storage_key=storage_key,
            file_format=file_format,
            mime_type=header.mime_type,
            file_size_bytes=total_bytes,
            file_sha256=digest.hexdigest(),
            sheet_name=header.sheet_name,
            row_count=profile.row_count,
            column_count=profile.column_count,
            exact_duplicate_group_count=profile.exact_duplicate_group_count,
            exact_duplicate_row_count=profile.exact_duplicate_row_count,
            validation_summary=profile.validation_summary,
            uploaded_by_id=org_ctx.principal.user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(dataset)
        db.flush()

        for col in profile.columns:
            db.add(
                DatasetColumn(
                    dataset_id=dataset.id,
                    name=col.name,
                    position=col.position,
                    inferred_type=col.inferred_type,
                    empty_count=col.empty_count,
                    distinct_count=col.distinct_count,
                    type_counts=col.type_counts,
                    sample_values=col.sample_values,
                    created_at=now,
                )
            )

        record_audit_event(
            db,
            action="dataset.uploaded",
            summary=f"Uploaded dataset '{dataset.name}' ({dataset.row_count} rows, {dataset.column_count} columns).",
            organization_id=org_ctx.organization_id,
            actor_user_id=org_ctx.principal.user.id,
            entity_type="dataset",
            entity_id=dataset.id,
            metadata={
                "original_filename": dataset.original_filename,
                "file_format": dataset.file_format,
                "row_count": dataset.row_count,
                "column_count": dataset.column_count,
                "file_sha256": dataset.file_sha256,
            },
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        return _to_detail(db, dataset)

    except PayloadTooLargeError:
        storage.safe_delete(temp_path)
        _audit_rejection(
            session_factory,
            org_ctx=org_ctx,
            filename=original_filename,
            reason_code="file_too_large",
            summary_text=f"Rejected upload '{original_filename}': file exceeds size limit.",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        raise
    except DatasetValidationError as exc:
        storage.safe_delete(temp_path)
        _audit_rejection(
            session_factory,
            org_ctx=org_ctx,
            filename=original_filename,
            reason_code=exc.reason_code,
            summary_text=f"Rejected upload '{original_filename}': {exc.message}",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        raise ValidationAppError(
            "The uploaded file could not be accepted.",
            code=ErrorCode.DATASET_VALIDATION_FAILED,
            details=[{"field": exc.field, "message": exc.message}],
        ) from exc
    except Exception:
        db.rollback()
        storage.safe_delete(temp_path)
        if committed_key is not None:
            storage.delete_key_best_effort(committed_key)
        raise


def list_datasets(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    q: str | None = None,
    file_format: FileFormat | None = None,
    uploaded_by_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = "created_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[DatasetSummary]:
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=DATASET_SORT_ALLOWLIST,
        default_key="created_at",
        sort_order=sort_order,
    )

    stmt = (
        select(Dataset, User.full_name)
        .join(User, User.id == Dataset.uploaded_by_id)
        .where(Dataset.organization_id == org_ctx.organization_id)
    )
    if search:
        pattern = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                Dataset.name.like(pattern, escape="!"),
                Dataset.original_filename.like(pattern, escape="!"),
            )
        )
    if file_format is not None:
        stmt = stmt.where(Dataset.file_format == file_format.value)
    if uploaded_by_id is not None:
        stmt = stmt.where(Dataset.uploaded_by_id == uploaded_by_id)
    if date_from is not None:
        stmt = stmt.where(Dataset.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        stmt = stmt.where(Dataset.created_at <= datetime.combine(date_to, time.max))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, Dataset.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [_to_summary(dataset, uploader_name) for dataset, uploader_name in rows]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def get_dataset_detail(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    dataset_id: int,
) -> DatasetDetail:
    dataset = _get_scoped_dataset(db, org_ctx.organization_id, dataset_id)
    return _to_detail(db, dataset)


def get_dataset_preview(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    dataset_id: int,
    page: int,
    page_size: int,
    settings: Settings,
) -> DatasetPreviewResponse:
    dataset = _get_scoped_dataset(db, org_ctx.organization_id, dataset_id)
    cols = list(
        db.execute(
            select(DatasetColumn.name)
            .where(DatasetColumn.dataset_id == dataset.id)
            .order_by(DatasetColumn.position.asc())
        ).scalars().all()
    )

    storage = LocalFileStorage(settings.data_dir)
    try:
        file_path = storage.resolve_key(dataset.storage_key)
        if not file_path.is_file():
            raise FileNotFoundError("Stored dataset file is missing.")
        items = read_preview_page(
            file_path,
            file_format=dataset.file_format,
            columns=cols,
            page=page,
            page_size=page_size,
            limits=_limits_from_settings(settings),
        )
    except (OSError, StoragePathError, DatasetValidationError) as exc:
        logger.error(
            "Unable to read stored dataset for preview",
            extra={"dataset_id": dataset.id, "error_type": type(exc).__name__},
        )
        raise AppError(
            "Unable to read the stored dataset file.",
            code=ErrorCode.INTERNAL_ERROR,
            status_code=500,
        ) from exc

    total = dataset.row_count
    pages = 0 if total == 0 else (total + page_size - 1) // page_size
    return DatasetPreviewResponse(
        columns=cols,
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=pages,
    )


def update_dataset(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    dataset_id: int,
    fields_set: set[str],
    name: str | None = None,
    description: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> DatasetDetail:
    dataset = _get_scoped_dataset(db, org_ctx.organization_id, dataset_id)
    changed_fields: list[str] = []
    if "name" in fields_set and name is not None and name != dataset.name:
        dataset.name = name
        changed_fields.append("name")
    if "description" in fields_set and description != dataset.description:
        dataset.description = description
        changed_fields.append("description")
    if changed_fields:
        dataset.updated_at = clock()

    record_audit_event(
        db,
        action="dataset.updated",
        summary=f"Updated dataset '{dataset.name}'.",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="dataset",
        entity_id=dataset.id,
        metadata={"changed_fields": changed_fields},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _to_detail(db, dataset)


def delete_dataset(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    dataset_id: int,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> None:
    dataset = _get_scoped_dataset(db, org_ctx.organization_id, dataset_id)

    blocking_job_ids = list(
        db.execute(
            select(ReconciliationJob.id)
            .where(
                ReconciliationJob.organization_id == org_ctx.organization_id,
                or_(
                    ReconciliationJob.dataset_a_id == dataset.id,
                    ReconciliationJob.dataset_b_id == dataset.id,
                ),
            )
            .order_by(ReconciliationJob.id.asc())
            .limit(10)
        ).scalars().all()
    )
    if blocking_job_ids:
        raise ConflictError(
            "This dataset is used by reconciliation jobs and cannot be deleted.",
            code=ErrorCode.DATASET_IN_USE,
            details=[
                {"field": "job_id", "message": f"Referenced by job #{job_id}."}
                for job_id in blocking_job_ids
            ],
        )

    storage_key = dataset.storage_key
    meta = {
        "name": dataset.name,
        "original_filename": dataset.original_filename,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
    }
    db.delete(dataset)
    record_audit_event(
        db,
        action="dataset.deleted",
        summary=f"Deleted dataset '{meta['name']}'.",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="dataset",
        entity_id=dataset_id,
        metadata=meta,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()

    # Delete the underlying file only after the DB commit succeeds; log orphan on failure.
    LocalFileStorage(settings.data_dir).delete_key_best_effort(storage_key)
