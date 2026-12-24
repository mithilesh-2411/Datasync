"""Pagination, LIKE escaping, search normalization, and sort allowlist tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy import Column, Integer, MetaData, String, Table

from app.core.enums import SortOrder
from app.core.errors import ErrorCode, ValidationAppError
from app.core.pagination import (
    Page,
    PaginationParams,
    compute_pages,
    escape_like,
    normalize_search_query,
    resolve_sort_column,
)


def test_page_envelope_and_pagination_params() -> None:
    empty = Page.create(items=[], page=1, page_size=20, total=0)
    assert empty.pages == 0
    assert empty.total == 0

    non_empty = Page.create(items=["a", "b"], page=2, page_size=20, total=41)
    assert non_empty.pages == 3
    assert compute_pages(40, 20) == 2

    params = PaginationParams(page=3, page_size=25)
    assert params.offset == 50

    with pytest.raises(ValidationError):
        PaginationParams(page=0)
    with pytest.raises(ValidationError):
        PaginationParams(page_size=101)
    with pytest.raises(ValidationError):
        PaginationParams(extra_param="nope")


def test_escape_like_and_normalize_search_query() -> None:
    assert escape_like("50%_done!") == "50!%!_done!!"
    assert normalize_search_query(None) is None
    assert normalize_search_query("   ") is None
    assert normalize_search_query("  payroll  ") == "payroll"

    with pytest.raises(ValidationAppError) as exc_info:
        normalize_search_query("x" * 201)
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


def test_resolve_sort_column_uses_allowlist() -> None:
    meta = MetaData()
    tbl = Table("items", meta, Column("id", Integer), Column("name", String(50)))
    allowlist = {"id": tbl.c.id, "name": tbl.c.name}

    expr = resolve_sort_column("name", allowlist=allowlist, default_key="id", sort_order=SortOrder.ASC)
    assert "items.name ASC" in str(expr)

    default_expr = resolve_sort_column(None, allowlist=allowlist, default_key="id", sort_order=SortOrder.DESC)
    assert "items.id DESC" in str(default_expr)

    with pytest.raises(ValidationAppError) as exc_info:
        resolve_sort_column("id; DROP TABLE users", allowlist=allowlist, default_key="id")
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
    assert exc_info.value.details[0]["field"] == "sort_by"
