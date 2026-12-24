"""Reconciliation job and results endpoints (05-api-blueprint.md §8)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context, require_org_role
from app.core.config import Settings
from app.core.deps import get_app_settings, get_client_ip, get_db, get_request_id
from app.core.enums import Classification, JobStatus, MemberRole, Scenario, SortOrder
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
from app.schemas.reconciliation import (
    JobDetail,
    JobSummary,
    ReconciliationCreateRequest,
    ResultItem,
)
from app.services.audit_service import record_standalone_audit_event
from app.services.reconciliation_service import (
    create_reconciliation_job,
    get_job_detail,
    get_job_results,
    list_jobs,
)

router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])

_LIST_PARAMS = frozenset(
    {"q", "status", "scenario", "dataset_id", "date_from", "date_to", "sort_by", "sort_order", "page", "page_size"}
)
_RESULTS_PARAMS = frozenset({"classification", "q", "sort_by", "sort_order", "page", "page_size"})


def _session_factory(request: Request):
    return getattr(request.app.state, "session_factory", None) or get_session_factory()


@router.post(
    "",
    response_model=JobDetail,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Validate compatibility and queue a reconciliation job",
)
def post_reconciliation(
    payload: ReconciliationCreateRequest,
    request: Request,
    response: Response,
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JobDetail:
    client_ip = get_client_ip(request)
    req_id = get_request_id(request)
    rule = build_default_rules(settings)["reconciliation_user"]

    limiter = RateLimiter(secret_key=settings.secret_key)
    rl_result = limiter.check_and_increment(
        db,
        rule=rule,
        identifier=str(org_ctx.principal.user.id),
    )
    db.commit()
    if not rl_result.allowed:
        record_standalone_audit_event(
            _session_factory(request),
            action="auth.rate_limited",
            summary="Rate limit exceeded for bucket 'reconciliation_user'.",
            organization_id=org_ctx.organization_id,
            actor_user_id=org_ctx.principal.user.id,
            metadata={"bucket": "reconciliation_user"},
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            request_id=req_id,
        )
        raise RateLimitedError(
            "Too many reconciliation jobs created. Please try again later.",
            retry_after_seconds=rl_result.retry_after_seconds,
        )

    job = create_reconciliation_job(
        db,
        org_ctx=org_ctx,
        name=payload.name,
        dataset_a_id=payload.dataset_a_id,
        dataset_b_id=payload.dataset_b_id,
        mapping_id=payload.mapping_id,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        request_id=req_id,
    )
    response.headers["Location"] = f"/api/v1/reconciliation/{job.id}"
    return job


@router.get("", response_model=Page[JobSummary], summary="List reconciliation jobs")
def get_reconciliation_jobs(
    request: Request,
    q: str | None = Query(default=None),
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    scenario: Scenario | None = Query(default=None),
    dataset_id: int | None = Query(default=None, ge=1),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[JobSummary]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_jobs(
        db,
        org_ctx=org_ctx,
        q=q,
        status_filter=status_filter,
        scenario=scenario,
        dataset_id=dataset_id,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{job_id}", response_model=JobDetail, summary="Get reconciliation job detail")
def get_reconciliation_job(
    job_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> JobDetail:
    return get_job_detail(db, org_ctx=org_ctx, job_id=job_id)


@router.get(
    "/{job_id}/results",
    response_model=Page[ResultItem],
    summary="List paginated reconciliation results with details and exception links",
)
def get_reconciliation_results(
    request: Request,
    job_id: int = Path(..., ge=1),
    classification: Classification | None = Query(default=None),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="id"),
    sort_order: SortOrder = Query(default=SortOrder.ASC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[ResultItem]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_RESULTS_PARAMS)
    return get_job_results(
        db,
        org_ctx=org_ctx,
        job_id=job_id,
        classification=classification,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
