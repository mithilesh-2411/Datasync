"""API v1 root router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints.audit import router as audit_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.dashboard import router as dashboard_router
from app.api.v1.endpoints.datasets import router as datasets_router
from app.api.v1.endpoints.exceptions import router as exceptions_router
from app.api.v1.endpoints.mappings import router as mappings_router
from app.api.v1.endpoints.organizations import router as organizations_router
from app.api.v1.endpoints.reconciliation import router as reconciliation_router
from app.api.v1.endpoints.reports import router as reports_router
from app.api.v1.endpoints.users import router as users_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(datasets_router)
api_v1_router.include_router(mappings_router)
api_v1_router.include_router(reconciliation_router)
api_v1_router.include_router(exceptions_router)
api_v1_router.include_router(dashboard_router)
api_v1_router.include_router(reports_router)
api_v1_router.include_router(audit_router)
