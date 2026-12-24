"""Column mapping endpoints (05-api-blueprint.md §7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context, require_org_role
from app.core.deps import get_client_ip, get_db, get_request_id
from app.core.enums import MemberRole, Scenario, SortOrder
from app.core.pagination import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    reject_unknown_query_params,
)
from app.schemas.mappings import (
    MappingCreateRequest,
    MappingDetail,
    MappingDuplicateRequest,
    MappingSummary,
)
from app.services.mapping_service import (
    create_mapping,
    delete_mapping,
    duplicate_mapping,
    get_mapping_detail,
    list_mappings,
    replace_mapping,
)

router = APIRouter(prefix="/mappings", tags=["mappings"])

_LIST_PARAMS = frozenset({"q", "scenario", "sort_by", "sort_order", "page", "page_size"})


@router.get("", response_model=Page[MappingSummary], summary="List column mappings")
def get_mappings(
    request: Request,
    q: str | None = Query(default=None),
    scenario: Scenario | None = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[MappingSummary]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_mappings(
        db,
        org_ctx=org_ctx,
        q=q,
        scenario=scenario,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.post(
    "",
    response_model=MappingDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a column mapping profile",
)
def post_mapping(
    payload: MappingCreateRequest,
    request: Request,
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> MappingDetail:
    return create_mapping(
        db,
        org_ctx=org_ctx,
        name=payload.name,
        description=payload.description,
        scenario=payload.scenario,
        fields=payload.fields,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.get("/{mapping_id}", response_model=MappingDetail, summary="Get mapping detail")
def get_mapping(
    mapping_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> MappingDetail:
    return get_mapping_detail(db, org_ctx=org_ctx, mapping_id=mapping_id)


@router.put("/{mapping_id}", response_model=MappingDetail, summary="Replace a column mapping profile")
def put_mapping(
    payload: MappingCreateRequest,
    request: Request,
    mapping_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> MappingDetail:
    return replace_mapping(
        db,
        org_ctx=org_ctx,
        mapping_id=mapping_id,
        name=payload.name,
        description=payload.description,
        scenario=payload.scenario,
        fields=payload.fields,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.post(
    "/{mapping_id}/duplicate",
    response_model=MappingDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate an existing column mapping profile",
)
def post_duplicate_mapping(
    payload: MappingDuplicateRequest,
    request: Request,
    mapping_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> MappingDetail:
    return duplicate_mapping(
        db,
        org_ctx=org_ctx,
        mapping_id=mapping_id,
        new_name=payload.name,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.delete(
    "/{mapping_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a column mapping profile (jobs retain snapshots)",
)
def remove_mapping(
    request: Request,
    mapping_id: int = Path(..., ge=1),
    org_ctx: OrganizationContext = Depends(
        require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> Response:
    delete_mapping(
        db,
        org_ctx=org_ctx,
        mapping_id=mapping_id,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
