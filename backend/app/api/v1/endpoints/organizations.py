"""Organization and membership endpoints (05-api-blueprint.md §5.1–5.2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedPrincipal, require_auth
from app.core.deps import get_client_ip, get_db, get_request_id
from app.core.enums import MemberRole, SortOrder
from app.core.pagination import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, Page, reject_unknown_query_params
from app.schemas.organizations import (
    MemberAddRequest,
    MemberOut,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrganizationDetail,
    OrganizationSummary,
    OrganizationUpdateRequest,
)
from app.services.organization_service import (
    add_member,
    change_member_role,
    create_organization,
    get_organization_detail,
    list_members,
    list_organizations,
    remove_member,
    update_organization,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])

_ORG_LIST_PARAMS = frozenset({"q", "page", "page_size", "sort_by", "sort_order"})
_MEMBER_LIST_PARAMS = frozenset({"q", "role", "is_active", "page", "page_size", "sort_by", "sort_order"})


@router.get(
    "",
    response_model=Page[OrganizationSummary],
    summary="List accessible organizations (all for Super Admin)",
)
def get_organizations(
    request: Request,
    q: str | None = Query(default=None),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    sort_by: str = Query(default="name"),
    sort_order: SortOrder = Query(default=SortOrder.ASC),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> Page[OrganizationSummary]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_ORG_LIST_PARAMS)
    return list_organizations(
        db,
        principal=principal,
        q=q,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post(
    "",
    response_model=OrganizationDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new organization (Super Admin or existing org Administrator)",
)
def post_organization(
    payload: OrganizationCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OrganizationDetail:
    return create_organization(
        db,
        principal=principal,
        name=payload.name,
        description=payload.description,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.get(
    "/{org_id}",
    response_model=OrganizationDetail,
    summary="Get organization profile and member count",
)
def get_organization(
    org_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OrganizationDetail:
    return get_organization_detail(db, principal=principal, org_id=org_id)


@router.patch(
    "/{org_id}",
    response_model=OrganizationDetail,
    summary="Update organization name or description",
)
def patch_organization(
    payload: OrganizationUpdateRequest,
    request: Request,
    org_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OrganizationDetail:
    return update_organization(
        db,
        principal=principal,
        org_id=org_id,
        fields_set=set(payload.model_fields_set),
        name=payload.name,
        description=payload.description,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.get(
    "/{org_id}/members",
    response_model=Page[MemberOut],
    summary="List organization members",
)
def get_organization_members(
    request: Request,
    org_id: int = Path(..., ge=1),
    q: str | None = Query(default=None),
    role: MemberRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    sort_by: str = Query(default="full_name"),
    sort_order: SortOrder = Query(default=SortOrder.ASC),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> Page[MemberOut]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_MEMBER_LIST_PARAMS)
    return list_members(
        db,
        principal=principal,
        org_id=org_id,
        q=q,
        role_filter=role,
        is_active=is_active,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post(
    "/{org_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an existing active user to the organization by email",
)
def post_organization_member(
    payload: MemberAddRequest,
    request: Request,
    org_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemberOut:
    return add_member(
        db,
        principal=principal,
        org_id=org_id,
        email=payload.email,
        role=payload.role,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.patch(
    "/{org_id}/members/{user_id}",
    response_model=MemberOut,
    summary="Change a member's organization role",
)
def patch_organization_member(
    payload: MemberRoleUpdateRequest,
    request: Request,
    org_id: int = Path(..., ge=1),
    user_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemberOut:
    return change_member_role(
        db,
        principal=principal,
        org_id=org_id,
        target_user_id=user_id,
        new_role=payload.role,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )


@router.delete(
    "/{org_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a member from the organization",
)
def delete_organization_member(
    request: Request,
    org_id: int = Path(..., ge=1),
    user_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> Response:
    remove_member(
        db,
        principal=principal,
        org_id=org_id,
        target_user_id=user_id,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
