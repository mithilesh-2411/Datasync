"""Targeted edge-case and config-boundary tests pushing app.engine coverage >= 95%."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.engine import EngineConfigError, reconcile
from app.engine.normalization import (
    format_canonical_datetime,
    format_canonical_decimal,
    parse_date,
    parse_number,
)


def _base_field(**overrides):
    field = {
        "position": 1,
        "dataset_a_column": "id",
        "dataset_b_column": "id",
        "is_key": True,
        "comparison_type": "string",
    }
    field.update(overrides)
    return field


def test_normalization_edge_cases() -> None:
    assert parse_number("   ") is None
    assert parse_number("1" * 65) is None
    assert format_canonical_decimal(Decimal("0")) == "0"
    assert format_canonical_decimal(Decimal("-0.00")) == "0"
    assert format_canonical_decimal(Decimal("12.3400")) == "12.34"
    assert format_canonical_decimal(Decimal("1E+3")) == "1000"
    assert parse_date("   ") is None
    assert format_canonical_datetime(datetime(2026, 1, 31, 14, 30, 0, 250000)) == "2026-01-31T14:30:00.25Z"


def test_key_evaluation_unexpected_error_emits_unprocessed() -> None:
    cfg = {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field()]}
    with patch("app.engine.matcher.normalize_string", side_effect=RuntimeError("boom")):
        out = reconcile([{"id": "E1"}], [{"id": "E1"}], cfg)
    assert out.stats.unprocessed_count == 2
    assert all(r.classification == "unprocessed" for r in out.results)


def test_exhaustive_config_validation_branches() -> None:
    valid_key = _base_field()
    bad_configs = [
        "not-a-mapping",
        {"schema_version": 1, "key_fields": ["id"], "fields": "not-a-seq"},
        {"schema_version": 1, "key_fields": ["id"], "fields": []},
        {"schema_version": 1, "key_fields": ["id"], "fields": ["bad-entry"]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(position=0)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(), _base_field(position=1, dataset_a_column="b", dataset_b_column="b", is_key=False)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(dataset_a_column="")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(dataset_b_column="")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(), _base_field(position=2, dataset_b_column="b", is_key=False)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(), _base_field(position=2, dataset_a_column="b", is_key=False)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [_base_field(comparison_type="decimal")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="n", dataset_b_column="n", is_key=False, comparison_type="number", numeric_tolerance=True)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="n", dataset_b_column="n", is_key=False, comparison_type="number", numeric_tolerance="abc")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="n", dataset_b_column="n", is_key=False, comparison_type="number", numeric_tolerance="NaN")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="n", dataset_b_column="n", is_key=False, comparison_type="number", numeric_tolerance="1000000000000000")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="n", dataset_b_column="n", is_key=False, comparison_type="number", numeric_tolerance="0.1234567")]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="s", dataset_b_column="s", is_key=False, comparison_type="string", date_formats=["%Y"])]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="d", dataset_b_column="d", is_key=False, comparison_type="date", date_formats=[])]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="d", dataset_b_column="d", is_key=False, comparison_type="date", date_formats=[""])]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="d", dataset_b_column="d", is_key=False, comparison_type="date", date_formats=["%Y" * 17])]},
        {"schema_version": 1, "key_fields": "id", "fields": [valid_key]},
        {"schema_version": 1, "key_fields": ["missing"], "fields": [valid_key]},
        {"schema_version": 1, "key_fields": ["id", "id"], "fields": [valid_key]},
        {"schema_version": 1, "key_fields": ["other"], "fields": [valid_key, _base_field(position=2, dataset_a_column="other", dataset_b_column="other", is_key=False)]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key, _base_field(position=2, dataset_a_column="k2", dataset_b_column="k2", is_key=True)]},
    ]
    for bad in bad_configs:
        with pytest.raises(EngineConfigError):
            reconcile([], [], bad)

    # Missing column on Dataset B
    with pytest.raises(EngineConfigError):
        reconcile([{"id": "1"}], [{"other": "1"}], {"schema_version": 1, "key_fields": ["id"], "fields": [valid_key]})
