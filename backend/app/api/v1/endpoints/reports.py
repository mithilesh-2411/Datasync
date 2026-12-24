"""Report generation, library, and download endpoints (05-api-blueprint.md §10)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterator

from fastapi import APIRouter, Depends, Path as ApiPath, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context, require_org_role
from app.core.config import Settings
from app.core.deps import get_app_settings, get_client_ip, get_db, get_request_id
from app.core.enums import JobStatus, MemberRole, ReportFormat, ReportStatus, SortOrder
from app.core.errors import RateLimitedError
from app.core.pagination import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    reject_unknown_query_params,
)
from app.core.rate_limit import RateLimiter, build_default_rules
from app.db.session import get_session_factory
from app.schemas.reports import ReportCreateRequest, ReportDetail
from app.services.audit_service import record_standalone_audit_event
from app.services.report_service import (
    create_report,
    get_report_detail,
    list_reports,
    prepare_report_download,
)

router = APIRouter(prefix="/reports", tags=["reports"])

_LIST_PARAMS = frozenset(
    {"date_from", "date_to", "job_status", "format", "status", "job_id", "sort_by", "sort_order", "page", "page_size"}
)


def _session_factory(request: Request):
    return getattr(request.app.state, "session_factory", None) or get_session_factory()


def _iter_file_chunks(path: Path, chunk_size: int = 65_536) -> Iterator[bytes]:
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            yield chunk


@router.post(
    "",
    response_model=ReportDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Generate an XLSX, CSV, or PDF report for a completed job",
)
def post_report(
    payload: ReportCreateRequest,
    request: Request,
    response: Response,
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ReportDetail:
    client_ip = get_client_ip(request)
    req_id = get_request_id(request)
    sf = _session_factory(request)
    rule = build_default_rules(settings)["report_user"]

    limiter = RateLimiter(secret_key=settings.secret_key)
    rl_result = limiter.check_and_increment(
        db,
        rule=rule,
        identifier=str(org_ctx.principal.user.id),
    )
    db.commit()
    if not rl_result.allowed:
        record_standalone_audit_event(
            sf,
            action="auth.rate_limited",
            summary="Rate limit exceeded for bucket 'report_user'.",
            organization_id=org_ctx.organization_id,
            actor_user_id=org_ctx.principal.user.id,
            metadata={"bucket": "report_user"},
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            request_id=req_id,
        )
        raise RateLimitedError(
            "Too many reports requested. Please try again later.",
            retry_after_seconds=rl_result.retry_after_seconds,
        )

    report = create_report(
        db,
        org_ctx=org_ctx,
        job_id=payload.job_id,
        fmt=payload.format,
        settings=settings,
        session_factory=sf,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        request_id=req_id,
    )
    response.headers["Location"] = f"/api/v1/reports/{report.id}"
    return report


@router.get("", response_model=Page[ReportDetail], summary="List organization reports")
def get_reports(
    request: Request,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    job_status: JobStatus | None = Query(default=None),
    fmt: ReportFormat | None = Query(default=None, alias="format"),
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    job_id: int | None = Query(default=None, ge=1),
    sort_by: str = Query(default="created_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[ReportDetail]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_reports(
        db,
        org_ctx=org_ctx,
        date_from=date_from,
        date_to=date_to,
        job_status=job_status,
        fmt=fmt,
        status_filter=status_filter,
        job_id=job_id,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{report_id}", response_model=ReportDetail, summary="Get report metadata")
def get_report(
    report_id: int = ApiPath(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> ReportDetail:
    return get_report_detail(db, org_ctx=org_ctx, report_id=report_id)


@router.get("/{report_id}/download", summary="Download a generated report file")
def download_report(
    request: Request,
    report_id: int = ApiPath(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    path, content_type, download_filename, file_size = prepare_report_download(
        db,
        org_ctx=org_ctx,
        report_id=report_id,
        settings=settings,
        session_factory=_session_factory(request),
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
    return StreamingResponse(
        _iter_file_chunks(path),
        media_type=content_type,
        headers={
            "Content-Length": str(file_size),
            "Content-Disposition": f'attachment; filename="{download_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
