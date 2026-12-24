"""Structured JSON logging with request-ID context and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

REDACTED = "[REDACTED]"

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
actor_user_id_var: ContextVar[int | None] = ContextVar("actor_user_id", default=None)
organization_id_var: ContextVar[int | None] = ContextVar("organization_id", default=None)

_SENSITIVE_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "csrf",
    "api_key",
    "apikey",
    "credential",
    "private_key",
)

_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_KV_SECRET_PATTERN = re.compile(
    r"((?:password|secret_key|secret|smtp_password|access_token|csrf_token|x-csrf-token|"
    r"token|api_key|apikey|authorization|set-cookie|cookie)\s*[:=]\s*)"
    r"([^\s,;\"']+)",
    re.IGNORECASE,
)

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def redact_string(value: str) -> str:
    masked = _BEARER_PATTERN.sub(rf"\1{REDACTED}", value)
    masked = _JWT_PATTERN.sub(REDACTED, masked)
    masked = _KV_SECRET_PATTERN.sub(rf"\1{REDACTED}", masked)
    return masked


def redact_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively redact secrets from structured log payloads."""

    if key is not None and is_sensitive_key(key):
        return REDACTED
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, dict):
        return {str(k): redact_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_string(str(value))


class JsonLogFormatter(logging.Formatter):
    """Render log records as single-line UTF-8 JSON with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.%fZ"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }

        req_id = request_id_var.get()
        if req_id is not None:
            payload["request_id"] = req_id
        actor_id = actor_user_id_var.get()
        if actor_id is not None:
            payload["actor_user_id"] = actor_id
        org_id = organization_id_var.get()
        if org_id is not None:
            payload["organization_id"] = org_id

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            payload[key] = redact_value(value, key=key)

        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack_info"] = redact_string(self.formatStack(record.stack_info))

        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str | int = "INFO") -> None:
    """Install the JSON formatter on the root logger idempotently."""

    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream_handler = logging.StreamHandler(stream=sys.stdout)
    stream_handler.setFormatter(JsonLogFormatter())
    root.addHandler(stream_handler)

    # Keep noisy third-party loggers aligned without dropping warnings/errors.
    for logger_name in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)
