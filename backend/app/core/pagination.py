"""Pagination, sorting allowlists, and LIKE-search escaping helpers."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.enums import SortOrder
from app.core.errors import ErrorCode, ValidationAppError

T = TypeVar("T")

DEFAULT_PAGE = 1
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_SEARCH_LENGTH = 200


class PaginationParams(BaseModel):
    """Standard query parameters for paginated list endpoints."""

    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=DEFAULT_PAGE, ge=1)
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class Page(BaseModel, Generic[T]):
    """Standard paginated response envelope (API blueprint §1)."""

    items: list[T]
    page: int
    page_size: int
    total: int
    pages: int

    @classmethod
    def create(
        cls,
        *,
        items: Sequence[T],
        page: int,
        page_size: int,
        total: int,
    ) -> Page[T]:
        pages = 0 if total == 0 else math.ceil(total / page_size)
        return cls(
            items=list(items),
            page=page,
            page_size=page_size,
            total=total,
            pages=pages,
        )


def compute_pages(total: int, page_size: int) -> int:
    """Return total page count (0 when ``total == 0``)."""

    if total <= 0:
        return 0
    return math.ceil(total / page_size)


def escape_like(value: str, *, escape_char: str = "!") -> str:
    """Escape LIKE wildcards for ``LIKE :pattern ESCAPE '!'`` queries."""

    return (
        value.replace(escape_char, escape_char + escape_char)
        .replace("%", escape_char + "%")
        .replace("_", escape_char + "_")
    )


def normalize_search_query(q: str | None, *, max_length: int = MAX_SEARCH_LENGTH) -> str | None:
    """Trim ``q``, treat blank as ``None``, and reject values longer than ``max_length``."""

    if q is None:
        return None
    trimmed = q.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_length:
        raise ValidationAppError(
            "Request validation failed.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[{"field": "q", "message": f"Search query must be at most {max_length} characters."}],
        )
    return trimmed


def resolve_sort_column(
    sort_by: str | None,
    *,
    allowlist: Mapping[str, Any],
    default_key: str,
    sort_order: SortOrder = SortOrder.DESC,
) -> Any:
    """Map an API ``sort_by`` string to a SQLAlchemy column via explicit allowlist."""

    key = default_key if sort_by is None else sort_by.strip()
    if key not in allowlist:
        allowed = ", ".join(sorted(allowlist))
        raise ValidationAppError(
            "Request validation failed.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[{"field": "sort_by", "message": f"Must be one of: {allowed}."}],
        )
    column = allowlist[key]
    return column.asc() if sort_order == SortOrder.ASC else column.desc()


def reject_unknown_query_params(
    query_keys: Sequence[str],
    *,
    allowed: set[str] | frozenset[str],
) -> None:
    """Reject unexpected query parameters with ``422 validation_error``."""

    unknown = sorted({key for key in query_keys if key not in allowed})
    if unknown:
        raise ValidationAppError(
            "Request validation failed.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[
                {"field": key, "message": "Unknown query parameter."}
                for key in unknown
            ],
        )


def paginate_query(
    db: Session,
    stmt: Select[Any],
    *,
    page: int,
    page_size: int,
) -> tuple[list[Any], int]:
    """Execute a count query and return ``(rows, total)`` for the requested page."""

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.execute(count_stmt).scalar_one())
    rows = list(
        db.execute(
            stmt.limit(page_size).offset((page - 1) * page_size)
        ).scalars().all()
    )
    return rows, total
