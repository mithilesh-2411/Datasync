"""FastAPI application factory for DataSync Enterprise."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.deps import get_db
from app.core.errors import ErrorCode, ServiceUnavailableError, register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.schemas.common import ErrorEnvelope, HealthResponse, ReadinessResponse

logger = logging.getLogger(__name__)

OPENAPI_TAGS: list[dict[str, str]] = [
    {"name": "health", "description": "Liveness and readiness probes."},
    {"name": "auth", "description": "Registration, login, tokens, logout, and account management."},
    {"name": "organizations", "description": "Organizations and membership administration."},
    {"name": "users", "description": "Platform user management (Super Admin only)."},
    {"name": "datasets", "description": "Dataset upload, profiling, previews, and lifecycle."},
    {"name": "mappings", "description": "Reusable column mapping profiles."},
    {"name": "reconciliation", "description": "Reconciliation jobs and results."},
    {"name": "exceptions", "description": "Exception triage, assignment, comments, and history."},
    {"name": "reports", "description": "XLSX, CSV, and PDF report generation and download."},
    {"name": "dashboard", "description": "Workspace KPIs and trend analytics."},
    {"name": "audit", "description": "Append-only audit trail."},
]


def _configure_openapi(app: FastAPI) -> None:
    """Attach Bearer security scheme metadata to the OpenAPI document."""

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=OPENAPI_TAGS,
        )
        components = schema.setdefault("components", {})
        security_schemes = components.setdefault("securitySchemes", {})
        security_schemes["BearerAuth"] = {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "Bearer JWT obtained from POST /api/v1/auth/token. "
                "Browser clients authenticate via HttpOnly cookie + X-CSRF-Token."
            ),
        }
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


def create_app(
    settings: Settings | None = None,
    *,
    configure_app_logging: bool = True,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""

    app_settings = settings or get_settings()
    if configure_app_logging:
        configure_logging(app_settings.python_log_level)

    docs_url = "/docs" if app_settings.docs_enabled else None
    redoc_url = "/redoc" if app_settings.docs_enabled else None
    openapi_url = "/openapi.json" if app_settings.docs_enabled else None

    app = FastAPI(
        title="DataSync Enterprise API",
        version=__version__,
        description=(
            "Enterprise Data Reconciliation and Exception Management Platform. "
            "Organization-scoped endpoints require the X-Organization-Id header. "
            "Unsafe cookie-authenticated requests require X-CSRF-Token."
        ),
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        openapi_tags=OPENAPI_TAGS,
    )
    app.state.settings = app_settings

    # Register standard error-envelope handlers.
    register_exception_handlers(app)

    # CORS allows only configured exact origins with credentials.
    if app_settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-CSRF-Token",
                "X-Organization-Id",
                "X-Request-ID",
            ],
            expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
        )

    # Outer middleware guarantees request IDs and access logs on every response,
    # including CORS preflights and errors.
    app.add_middleware(
        RequestContextMiddleware,
        trusted_proxy_hops=app_settings.trusted_proxy_hops,
    )

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["health"],
        summary="Liveness probe (no database check)",
    )
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="datasync-enterprise",
            version=__version__,
        )

    @app.get(
        "/ready",
        response_model=ReadinessResponse,
        responses={503: {"model": ErrorEnvelope}},
        tags=["health"],
        summary="Readiness probe (executes SELECT 1)",
    )
    def ready(db: Session = Depends(get_db)) -> ReadinessResponse:
        try:
            db.execute(text("SELECT 1")).scalar_one()
        except Exception as exc:
            logger.warning("Readiness database check failed", extra={"error_type": type(exc).__name__})
            raise ServiceUnavailableError(
                "Database dependency is unavailable.",
                code=ErrorCode.SERVICE_UNAVAILABLE,
            ) from exc
        return ReadinessResponse(status="ready", database="ok")

    app.include_router(api_v1_router)

    if app_settings.docs_enabled:
        _configure_openapi(app)

    return app
