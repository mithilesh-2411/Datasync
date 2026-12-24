"""Common Pydantic schema primitives shared across API modules."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PlainSerializer

from app.core.clock import format_utc_iso

UTCDatetime = Annotated[
    datetime,
    PlainSerializer(format_utc_iso, return_type=str, when_used="json"),
]


class StrictBaseModel(BaseModel):
    """Base schema rejecting unexpected request fields (``extra='forbid'``)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "datasync-enterprise"
    version: str


class ReadinessResponse(BaseModel):
    status: str = "ready"
    database: str = "ok"


def serialize_extra_value(value: Any) -> Any:
    """Placeholder helper if future modules share custom JSON encoding."""

    if isinstance(value, datetime):
        return format_utc_iso(value)
    return value
