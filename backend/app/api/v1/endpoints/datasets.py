"""Dataset management and upload endpoints (05-api-blueprint.md §6)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context, require_org_role
from app.core.config import Settings
from app.core.deps import get_app_settings, get_client_ip, get_db, get_request_id
from app.core.enums import FileFormat, MemberRole, SortOrder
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
from app.schemas.datasets import (
    DatasetDetail,
    DatasetPreviewResponse,
    DatasetSummary,
    DatasetUpdateRequest,
)
from app.services.audit_service import record_standalone_audit_event
from app.services.dataset_service import (
    delete_dataset,
    get_dataset_detail,
    get_dataset_preview,
    list_datasets,
    update_dataset,
    upload_dataset,
)

router = APIRouter(prefix="/datasets", tags=["datasets"])

_LIST_PARAMS = frozenset(
    {"q", "file_format", "uploaded_by_id", "date_from", "date_to", "sort_by", "sort_order", "page", "page_size"}
)
_PREVIEW_PARAMS = frozenset({"page", "page_size"})


def _session_factory(request: Request):
    return getattr(request.app.state, "session_factory", None) or get_session_factory()


@router.post(
    "/upload",
    response_model=DatasetDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a CSV or XLSX dataset",
)
async def post_dataset_upload(
    request: Request,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> DatasetDetail:
    client_ip = get_client_ip(request)
    req_id = get_request_id(request)
    sf = _session_factory(request)
    rule = build_default_rules(settings)["upload_user"]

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
            summary="Rate limit exceeded for bucket 'upload_user'.",
            organization_id=org_ctx.organization_id,
            actor_user_id=org_ctx.principal.user.id,
            metadata={"bucket": "upload_user"},
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent"),
            request_id=req_id,
        )
        raise RateLimitedError(
            "Too many dataset uploads. Please try again later.",
            retry_after_seconds=rl_result.retry_after_seconds,
        )

    return await upload_dataset(
        db,
        org_ctx=org_ctx,
        upload=file,
        raw_name=name,
        raw_description=description,
        settings=settings,
        session_factory=sf,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
        request_id=req_id,
    )


@router.get(
    "",
    response_model=Page[DatasetSummary],
    summary="List datasets in the active organization",
)
def get_datasets(
    request: Request,
    q: str | None = Query(default=None),
    file_format: FileFormat | None = Query(default=None),
    uploaded_by_id: int | None = Query(default=None, ge=1),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[DatasetSummary]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_datasets(
        db,
        org_ctx=org_ctx,
        q=q,
        file_format=file_format,
        uploaded_by_id=uploaded_by_id,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{dataset_id}",
    response_model=DatasetDetail,
    summary="Get dataset metadata, column profile, and validation summary",
)
def get_dataset(
    dataset_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> DatasetDetail:
    return get_dataset_detail(db, org_ctx=org_ctx, dataset_id=dataset_id)


@router.get(
    "/{dataset_id}/preview",
    response_model=DatasetPreviewResponse,
    summary="Preview raw stored rows of a dataset",
)
def get_preview(
    request: Request,
    dataset_id: int = Path(..., ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> DatasetPreviewResponse:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_PREVIEW_PARAMS)
    return get_dataset_preview(
        db,
        org_ctx=org_ctx,
        dataset_id=dataset_id,
        page=page,
        page_size=page_size,
        settings=settings,
    )


@router.patch(
    "/{dataset_id}",
    response_model=DatasetDetail,
    summary="Update dataset name or description",
)
def patch_dataset(
    payload: DatasetUpdateRequest,
    request: Request,
    dataset_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> DatasetDetail:
    return update_dataset(
        db,
        org_ctx=org_ctx,
        dataset_id=dataset_id,
        fields_set=set(payload.model_fields_set),
        name=payload.name,
        description=payload.description,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.delete(
    "/{dataset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unused dataset",
)
def remove_dataset(
    request: Request,
    dataset_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    delete_dataset(
        db,
        org_ctx=org_ctx,
        dataset_id=dataset_id,
        settings=settings,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
