"""API v1 root router. Feature endpoints are registered starting in Phase 4."""

from __future__ import annotations

from fastapi import APIRouter

api_v1_router = APIRouter(prefix="/api/v1")
