"""Pydantic schemas for organizations and organization memberships."""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from app.core.enums import MemberRole
from app.schemas.auth import normalize_email
from app.schemas.common import StrictBaseModel, UTCDatetime


class OrganizationCreateRequest(StrictBaseModel):
    name: str = Field(..., max_length=200)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Organization name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class OrganizationUpdateRequest(StrictBaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Organization name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> OrganizationUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Organization name cannot be null.")
        return self


class OrganizationCreatorSummary(StrictBaseModel):
    id: int
    full_name: str


class OrganizationSummary(StrictBaseModel):
    id: int
    name: str
    slug: str
    description: str | None = None
    role: str
    created_at: UTCDatetime
    updated_at: UTCDatetime


class OrganizationDetail(OrganizationSummary):
    created_by: OrganizationCreatorSummary
    member_count: int


class MemberAddRequest(StrictBaseModel):
    email: str = Field(..., max_length=254)
    role: MemberRole

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)


class MemberRoleUpdateRequest(StrictBaseModel):
    role: MemberRole


class MemberOut(StrictBaseModel):
    user_id: int
    email: str
    full_name: str
    role: MemberRole
    is_active: bool
    created_at: UTCDatetime
    updated_at: UTCDatetime
