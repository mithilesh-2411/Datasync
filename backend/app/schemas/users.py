"""Pydantic schemas for Super Admin platform user management."""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from app.core.enums import SystemRole
from app.schemas.common import StrictBaseModel, UTCDatetime


class UserAdminUpdateRequest(StrictBaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    system_role: SystemRole | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Full name must be between 2 and 150 characters.")
        return trimmed

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> UserAdminUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("Full name cannot be null.")
        if "system_role" in self.model_fields_set and self.system_role is None:
            raise ValueError("System role cannot be null.")
        if "is_active" in self.model_fields_set and self.is_active is None:
            raise ValueError("Active status cannot be null.")
        return self


class UserAdminOut(StrictBaseModel):
    id: int
    email: str
    full_name: str
    system_role: SystemRole
    is_active: bool
    last_login_at: UTCDatetime | None = None
    created_at: UTCDatetime
    updated_at: UTCDatetime
