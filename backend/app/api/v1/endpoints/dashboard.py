"""Organization analytics dashboard endpoint (05-api-blueprint.md §11)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context
from app.core.deps import get_db
from app.core.enums import Scenario
from app.core.pagination import reject_unknown_query_params
from app.schemas.dashboard import DashboardResponse
from app.services.dashboard_service import build_dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_QUERY_PARAMS = frozenset({"days", "scenario"})


@router.get("", response_model=DashboardResponse, summary="Get organization reconciliation dashboard")
def get_dashboard(
    request: Request,
    days: int = Query(default=30, ge=7, le=365),
    scenario: Scenario | None = Query(default=None),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_QUERY_PARAMS)
    return build_dashboard(db, org_ctx=org_ctx, days=days, scenario=scenario)
