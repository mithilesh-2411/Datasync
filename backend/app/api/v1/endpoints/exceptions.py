"""Exception management endpoints (05-api-blueprint.md §9)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Path, Query, Request, status
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context, require_org_role
from app.core.config import Settings
from app.core.deps import get_app_settings, get_client_ip, get_db, get_request_id
from app.core.enums import ExceptionCategory, ExceptionStatus, MemberRole, SortOrder
from app.core.pagination import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    reject_unknown_query_params,
)
from app.db.session import get_session_factory
from app.schemas.exceptions import (
    ExceptionCommentCreateRequest,
    ExceptionCommentOut,
    ExceptionDetail,
    ExceptionListItem,
    ExceptionPatchRequest,
)
from app.services.exception_service import (
    add_exception_comment,
    get_exception_detail,
    list_exceptions,
    update_exception,
)

router = APIRouter(prefix="/exceptions", tags=["exceptions"])

_LIST_PARAMS = frozenset(
    {
        "status",
        "category",
        "job_id",
        "assignee_id",
        "unassigned",
        "date_from",
        "date_to",
        "q",
        "sort_by",
        "sort_order",
        "page",
        "page_size",
    }
)


def _session_factory(request: Request):
    return getattr(request.app.state, "session_factory", None) or get_session_factory()


@router.get("", response_model=Page[ExceptionListItem], summary="List organization exceptions")
def get_exceptions(
    request: Request,
    status_filter: ExceptionStatus | None = Query(default=None, alias="status"),
    category: ExceptionCategory | None = Query(default=None),
    job_id: int | None = Query(default=None, ge=1),
    assignee_id: int | None = Query(default=None, ge=1),
    unassigned: bool = Query(default=False),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[ExceptionListItem]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_exceptions(
        db,
        org_ctx=org_ctx,
        status_filter=status_filter,
        category=category,
        job_id=job_id,
        assignee_id=assignee_id,
        unassigned=unassigned,
        date_from=date_from,
        date_to=date_to,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{exception_id}", response_model=ExceptionDetail, summary="Get exception case detail")
def get_exception(
    exception_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> ExceptionDetail:
    return get_exception_detail(db, org_ctx=org_ctx, exception_id=exception_id)


@router.patch(
    "/{exception_id}",
    response_model=ExceptionDetail,
    summary="Assign/unassign and/or transition exception status",
)
def patch_exception(
    payload: ExceptionPatchRequest,
    request: Request,
    exception_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ExceptionDetail:
    return update_exception(
        db,
        org_ctx=org_ctx,
        exception_id=exception_id,
        has_assignee_field="assignee_id" in payload.model_fields_set,
        assignee_id=payload.assignee_id,
        target_status=payload.status,
        note=payload.note,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
        session_factory=_session_factory(request),
        settings=settings,
    )


@router.post(
    "/{exception_id}/comments",
    response_model=ExceptionCommentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an investigation comment to an exception",
)
def post_exception_comment(
    payload: ExceptionCommentCreateRequest,
    request: Request,
    exception_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> ExceptionCommentOut:
    return add_exception_comment(
        db,
        org_ctx=org_ctx,
        exception_id=exception_id,
        body=payload.body,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
