"""HTTP middleware and request-context helpers."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Iterable

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ErrorCode, ForbiddenError, error_response
from app.core.logging import request_id_var

logger = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-ID"


def resolve_request_id(raw_value: str | None) -> str:
    """Reuse an incoming value only if it is a valid UUID; otherwise generate UUID4."""

    if raw_value:
        candidate = raw_value.strip()
        try:
            return str(uuid.UUID(candidate))
        except ValueError:
            pass
    return str(uuid.uuid4())


def extract_client_ip(request: Request, trusted_proxy_hops: int = 1) -> str:
    """Return the client IP honoring ``TRUSTED_PROXY_HOPS`` behind a reverse proxy.

    When behind ``N`` trusted proxies, the rightmost ``N`` entries of
    ``X-Forwarded-For`` were appended by trusted infrastructure, so the client
    address is taken immediately before them. When no forwarded header exists or
    ``trusted_proxy_hops == 0``, falls back to ``request.client.host``.
    """

    direct_host = request.client.host if request.client is not None else ""
    if trusted_proxy_hops <= 0:
        return direct_host or "unknown"

    forwarded_for = request.headers.get("x-forwarded-for")
    if not forwarded_for:
        return direct_host or "unknown"

    hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    if not hops:
        return direct_host or "unknown"

    index = max(0, len(hops) - trusted_proxy_hops)
    return hops[index]


def validate_request_origin(request: Request, allowed_origins: Iterable[str]) -> None:
    """Reject requests whose ``Origin`` header is present and not allowlisted.

    Used on browser authentication endpoints (``login``, ``register``, ``token``).
    Requests without an ``Origin`` header (e.g., curl or server-to-server API
    clients) are permitted.
    """

    origin = request.headers.get("origin")
    if not origin:
        return
    normalized_origin = origin.strip().rstrip("/")
    allowed = {item.strip().rstrip("/") for item in allowed_origins if item.strip()}
    if normalized_origin not in allowed:
        raise ForbiddenError(
            "Request origin is not allowed.",
            code=ErrorCode.ORIGIN_NOT_ALLOWED,
        )


class RequestContextMiddleware:
    """Pure ASGI middleware attaching request IDs and structured access logs.

    Implemented as pure ASGI rather than ``BaseHTTPMiddleware`` so streaming
    uploads/downloads and exception handling are never buffered or masked.
    """

    def __init__(self, app: ASGIApp, *, trusted_proxy_hops: int = 1) -> None:
        self.app = app
        self.trusted_proxy_hops = trusted_proxy_hops

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        req_id = resolve_request_id(headers.get(REQUEST_ID_HEADER))
        state = scope.setdefault("state", {})
        state["request_id"] = req_id

        token = request_id_var.set(req_id)
        start = time.perf_counter()
        status_code = 500
        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))
        client = scope.get("client")
        client_host = client[0] if client else ""

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                response_headers = MutableHeaders(scope=message)
                response_headers[REQUEST_ID_HEADER] = req_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception(
                "Unhandled error escaping ASGI pipeline",
                extra={"method": method, "path": path},
            )
            response = error_response(
                status_code=500,
                code=ErrorCode.INTERNAL_ERROR,
                message="An unexpected error occurred.",
            )
            response.headers[REQUEST_ID_HEADER] = req_id
            status_code = 500
            await response(scope, receive, send)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            # Determine client IP safely without constructing a full Request object.
            if self.trusted_proxy_hops > 0 and headers.get("x-forwarded-for"):
                hops = [p.strip() for p in headers["x-forwarded-for"].split(",") if p.strip()]
                client_ip = hops[max(0, len(hops) - self.trusted_proxy_hops)] if hops else client_host
            else:
                client_ip = client_host
            logger.info(
                "HTTP request completed",
                extra={
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "client_ip": client_ip or "unknown",
                },
            )
            request_id_var.reset(token)
