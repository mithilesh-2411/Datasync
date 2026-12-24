"""Pydantic schemas for authentication and self-service account endpoints."""

from __future__ import annotations

import re

from pydantic import Field, field_validator

from app.core.enums import MemberRole, SystemRole
from app.schemas.common import StrictBaseModel, UTCDatetime

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    """Trim, lowercase, and validate an email address (≤ 254 chars)."""

    cleaned = value.strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise ValueError("Enter a valid email address.")
    return cleaned


class RegisterRequest(StrictBaseModel):
    """Public registration payload. Role fields are strictly forbidden."""

    full_name: str = Field(..., max_length=200)
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1, max_length=128)
    organization_name: str = Field(..., max_length=200)

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Full name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("organization_name")
    @classmethod
    def _validate_org_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Organization name must be between 2 and 150 characters.")
        return trimmed

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)


class LoginRequest(StrictBaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)


class ProfileUpdateRequest(StrictBaseModel):
    full_name: str = Field(..., max_length=200)

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2 or len(trimmed) > 150:
            raise ValueError("Full name must be between 2 and 150 characters.")
        return trimmed


class ChangePasswordRequest(StrictBaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=1, max_length=128)


class UserResponse(StrictBaseModel):
    id: int
    email: str
    full_name: str
    system_role: SystemRole
    is_active: bool
    last_login_at: UTCDatetime | None = None
    created_at: UTCDatetime


class MembershipSummary(StrictBaseModel):
    organization_id: int
    organization_name: str
    organization_slug: str
    role: MemberRole


class AuthContextResponse(StrictBaseModel):
    user: UserResponse
    memberships: list[MembershipSummary]


class TokenResponse(StrictBaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
