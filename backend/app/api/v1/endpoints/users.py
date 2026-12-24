"""Super Admin platform user management endpoints (05-api-blueprint.md §5.3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedPrincipal, require_super_admin
from app.core.deps import get_client_ip, get_db, get_request_id
from app.core.enums import SortOrder, SystemRole
from app.core.pagination import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, Page, reject_unknown_query_params
from app.schemas.users import UserAdminOut, UserAdminUpdateRequest
from app.services.user_service import list_users, update_user

router = APIRouter(prefix="/users", tags=["users"])

_USER_LIST_PARAMS = frozenset({"q", "system_role", "is_active", "page", "page_size", "sort_by", "sort_order"})


@router.get(
    "",
    response_model=Page[UserAdminOut],
    summary="List platform users (Super Admin only)",
)
def get_users(
    request: Request,
    q: str | None = Query(default=None),
    system_role: SystemRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    sort_by: str = Query(default="full_name"),
    sort_order: SortOrder = Query(default=SortOrder.ASC),
    _principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> Page[UserAdminOut]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_USER_LIST_PARAMS)
    return list_users(
        db,
        q=q,
        system_role=system_role,
        is_active=is_active,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.patch(
    "/{user_id}",
    response_model=UserAdminOut,
    summary="Update a platform user's name, system role, or active status (Super Admin only)",
)
def patch_user(
    payload: UserAdminUpdateRequest,
    request: Request,
    user_id: int = Path(..., ge=1),
    principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserAdminOut:
    return update_user(
        db,
        actor=principal,
        target_user_id=user_id,
        fields_set=set(payload.model_fields_set),
        full_name=payload.full_name,
        system_role=payload.system_role,
        is_active=payload.is_active,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
    )
