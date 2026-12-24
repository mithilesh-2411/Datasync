"""Pydantic schemas for exception management (05-api-blueprint.md §9)."""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from app.core.enums import (
    Classification,
    ExceptionCategory,
    ExceptionHistoryAction,
    ExceptionStatus,
)
from app.schemas.common import StrictBaseModel, UTCDatetime
from app.schemas.reconciliation import ResultDetailOut


class ExceptionJobRef(StrictBaseModel):
    id: int
    name: str


class ExceptionAssigneeRef(StrictBaseModel):
    id: int
    full_name: str
    email: str


class ExceptionActorRef(StrictBaseModel):
    id: int
    full_name: str


class ExceptionListItem(StrictBaseModel):
    id: int
    title: str
    category: ExceptionCategory
    status: ExceptionStatus
    record_key: str | None = None
    job: ExceptionJobRef
    assignee: ExceptionAssigneeRef | None = None
    created_at: UTCDatetime
    updated_at: UTCDatetime
    resolved_at: UTCDatetime | None = None
    closed_at: UTCDatetime | None = None


class ExceptionResultRef(StrictBaseModel):
    id: int
    classification: Classification
    record_key: str | None = None
    row_numbers_a: list[int] | None = None
    row_numbers_b: list[int] | None = None
    details: list[ResultDetailOut]


class ExceptionCommentOut(StrictBaseModel):
    id: int
    body: str
    author: ExceptionActorRef
    created_at: UTCDatetime


class ExceptionHistoryOut(StrictBaseModel):
    id: int
    action: ExceptionHistoryAction
    actor: ExceptionActorRef | None = None
    from_value: str | None = None
    to_value: str | None = None
    from_label: str | None = None
    to_label: str | None = None
    note: str | None = None
    created_at: UTCDatetime


class ExceptionDetail(ExceptionListItem):
    result: ExceptionResultRef
    comments: list[ExceptionCommentOut]
    history: list[ExceptionHistoryOut]
    available_transitions: list[ExceptionStatus]


class ExceptionPatchRequest(StrictBaseModel):
    assignee_id: int | None = Field(default=None, ge=1)
    status: ExceptionStatus | None = None
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("note")
    @classmethod
    def _validate_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed or len(trimmed) > 4000:
            raise ValueError("Note must be between 1 and 4000 characters after trimming.")
        return trimmed

    @model_validator(mode="after")
    def _require_change_field(self) -> ExceptionPatchRequest:
        has_assignee = "assignee_id" in self.model_fields_set
        has_status = "status" in self.model_fields_set and self.status is not None
        if not has_assignee and not has_status:
            raise ValueError("At least one of assignee_id or status must be provided.")
        return self


class ExceptionCommentCreateRequest(StrictBaseModel):
    body: str = Field(..., max_length=4500)

    @field_validator("body")
    @classmethod
    def _validate_body(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed or len(trimmed) > 4000:
            raise ValueError("Comment body must be between 1 and 4000 characters after trimming.")
        return trimmed
