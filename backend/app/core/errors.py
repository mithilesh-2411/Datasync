"""Application error hierarchy, stable error codes, and FastAPI handlers.

Every non-2xx API response uses the contract defined in
``docs/phase-01/05-api-blueprint.md`` §2:

    {
        "error": {
            "code": "...",
            "message": "...",
            "details": [...],
            "request_id": "..."
        }
    }
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)


class ErrorCode:
    """Stable error codes from docs/phase-01/05-api-blueprint.md §2."""

    ORGANIZATION_REQUIRED = "organization_required"
    CURRENT_PASSWORD_INVALID = "current_password_invalid"
    AUTHENTICATION_REQUIRED = "authentication_required"
    INVALID_CREDENTIALS = "invalid_credentials"
    TOKEN_INVALID = "token_invalid"
    TOKEN_EXPIRED = "token_expired"
    TOKEN_REVOKED = "token_revoked"
    FORBIDDEN = "forbidden"
    ORGANIZATION_ACCESS_DENIED = "organization_access_denied"
    CSRF_FAILED = "csrf_failed"
    ORIGIN_NOT_ALLOWED = "origin_not_allowed"
    FORBIDDEN_QUERY_PARAMETER = "forbidden_query_parameter"
    NOT_FOUND = "not_found"
    USER_NOT_FOUND = "user_not_found"
    EMAIL_ALREADY_REGISTERED = "email_already_registered"
    MEMBER_ALREADY_EXISTS = "member_already_exists"
    MAPPING_NAME_EXISTS = "mapping_name_exists"
    LAST_ADMINISTRATOR = "last_administrator"
    LAST_SUPER_ADMIN = "last_super_admin"
    CANNOT_DEACTIVATE_SELF = "cannot_deactivate_self"
    ASSIGNEE_HAS_ACTIVE_EXCEPTIONS = "assignee_has_active_exceptions"
    DATASET_IN_USE = "dataset_in_use"
    RESULTS_NOT_READY = "results_not_ready"
    INVALID_STATUS_TRANSITION = "invalid_status_transition"
    REPORT_REQUIRES_COMPLETED_JOB = "report_requires_completed_job"
    REPORT_NOT_AVAILABLE = "report_not_available"
    REPORT_FILE_MISSING = "report_file_missing"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    VALIDATION_ERROR = "validation_error"
    DATASET_VALIDATION_FAILED = "dataset_validation_failed"
    MAPPING_INVALID = "mapping_invalid"
    MAPPING_INCOMPATIBLE = "mapping_incompatible"
    DATASET_PAIR_INVALID = "dataset_pair_invalid"
    INVALID_ASSIGNEE = "invalid_assignee"
    NOTE_REQUIRED = "note_required"
    RATE_LIMITED = "rate_limited"
    INTERNAL_ERROR = "internal_error"
    REPORT_GENERATION_FAILED = "report_generation_failed"
    SERVICE_UNAVAILABLE = "service_unavailable"


class AppError(Exception):
    """Base class for domain and HTTP-mapped application errors."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = ErrorCode.INTERNAL_ERROR

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details: list[dict[str, Any]] = list(details) if details is not None else []
        self.headers: dict[str, str] = dict(headers) if headers is not None else {}


class BadRequestError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = ErrorCode.VALIDATION_ERROR


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = ErrorCode.AUTHENTICATION_REQUIRED


class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = ErrorCode.FORBIDDEN


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = ErrorCode.NOT_FOUND


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = ErrorCode.INVALID_STATUS_TRANSITION


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = ErrorCode.PAYLOAD_TOO_LARGE


class ValidationAppError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = ErrorCode.VALIDATION_ERROR


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = ErrorCode.RATE_LIMITED

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        *,
        retry_after_seconds: int,
    ) -> None:
        retry_after = max(1, int(retry_after_seconds))
        super().__init__(
            message,
            code=ErrorCode.RATE_LIMITED,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
        )
        self.retry_after_seconds = retry_after


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = ErrorCode.SERVICE_UNAVAILABLE


def current_request_id(request: Request | None = None) -> str:
    if request is not None:
        req_id = getattr(request.state, "request_id", None)
        if req_id:
            return str(req_id)
    return request_id_var.get() or ""


def build_error_envelope(
    *,
    code: str,
    message: str,
    request_id: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": list(details) if details is not None else [],
            "request_id": request_id,
        }
    }


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request: Request | None = None,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    req_id = current_request_id(request)
    response_headers = dict(headers) if headers else {}
    if req_id:
        response_headers.setdefault("X-Request-ID", req_id)
    return JSONResponse(
        status_code=status_code,
        content=build_error_envelope(
            code=code,
            message=message,
            request_id=req_id,
            details=details,
        ),
        headers=response_headers,
    )


def _format_validation_details(exc: RequestValidationError) -> list[dict[str, str]]:
    details: list[dict[str, str]] = []
    for err in exc.errors():
        loc = err.get("loc", ())
        # Drop leading transport location ("body", "query", "path", "header") when followed by field name.
        parts = [str(part) for part in loc]
        if len(parts) > 1 and parts[0] in {"body", "query", "path", "header", "cookie"}:
            parts = parts[1:]
        field_name = ".".join(parts) if parts else "request"
        msg = str(err.get("msg", "Invalid value."))
        # Never echo raw password inputs in validation error messages.
        if "password" in field_name.lower() and "value" in msg.lower():
            msg = "Invalid password."
        details.append({"field": field_name, "message": msg})
    return details


_HTTP_STATUS_CODE_MAP: dict[int, tuple[str, str]] = {
    400: (ErrorCode.VALIDATION_ERROR, "Bad request."),
    401: (ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required."),
    403: (ErrorCode.FORBIDDEN, "You do not have permission to perform this action."),
    404: (ErrorCode.NOT_FOUND, "The requested resource was not found."),
    405: (ErrorCode.VALIDATION_ERROR, "Method not allowed."),
    409: (ErrorCode.INVALID_STATUS_TRANSITION, "Request conflicts with the current state."),
    413: (ErrorCode.PAYLOAD_TOO_LARGE, "Request payload exceeds the maximum allowed size."),
    422: (ErrorCode.VALIDATION_ERROR, "Request validation failed."),
    429: (ErrorCode.RATE_LIMITED, "Too many requests."),
    503: (ErrorCode.SERVICE_UNAVAILABLE, "Service is temporarily unavailable."),
}


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standard error-envelope handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request=request,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code=ErrorCode.VALIDATION_ERROR,
            message="Request validation failed.",
            request=request,
            details=_format_validation_details(exc),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        default_code, default_message = _HTTP_STATUS_CODE_MAP.get(
            exc.status_code,
            (ErrorCode.INTERNAL_ERROR, "Request failed."),
        )
        message = default_message
        if exc.status_code < 500 and isinstance(exc.detail, str) and exc.detail.strip():
            message = exc.detail
        headers = dict(exc.headers) if exc.headers else None
        return error_response(
            status_code=exc.status_code,
            code=default_code,
            message=message,
            request=request,
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled application error",
            extra={
                "method": request.method,
                "path": request.url.path,
            },
        )
        return error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code=ErrorCode.INTERNAL_ERROR,
            message="An unexpected error occurred.",
            request=request,
        )
