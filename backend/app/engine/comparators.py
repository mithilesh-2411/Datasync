"""Paired-record field validation and comparison (§5.1–§5.5)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, localcontext

from app.engine.normalization import (
    format_canonical_decimal,
    format_canonical_datetime,
    is_empty,
    normalize_string,
    parse_boolean,
    parse_date,
    parse_number,
)
from app.engine.types import Detail, EngineConfig, FieldRule


def _raw_or_none(value: str | None) -> str | None:
    return None if is_empty(value) else value


def _compare_single_field(
    rule: FieldRule,
    raw_a: str | None,
    raw_b: str | None,
) -> Detail | None:
    """Validate and compare one mapped non-key field.

    Returns ``None`` when equal, or a ``Detail`` with ``invalid_value`` or
    ``value_mismatch`` while preserving raw non-empty side values.
    """

    empty_a = is_empty(raw_a)
    empty_b = is_empty(raw_b)
    val_a = None if empty_a else raw_a
    val_b = None if empty_b else raw_b
    field_name = rule.dataset_a_column

    if empty_a and empty_b:
        if rule.is_required:
            return Detail(
                field_name=field_name,
                detail_type="invalid_value",
                dataset_a_value=None,
                dataset_b_value=None,
                difference_description="Required value is empty in Dataset A and Dataset B",
            )
        return None

    if empty_a or empty_b:
        side = "Dataset A" if empty_a else "Dataset B"
        if rule.is_required:
            return Detail(
                field_name=field_name,
                detail_type="invalid_value",
                dataset_a_value=val_a,
                dataset_b_value=val_b,
                difference_description=f"Required value is empty in {side}",
            )
        return Detail(
            field_name=field_name,
            detail_type="value_mismatch",
            dataset_a_value=val_a,
            dataset_b_value=val_b,
            difference_description=f"Value is empty in {side}",
        )

    assert val_a is not None and val_b is not None

    cmp_type = rule.comparison_type
    if cmp_type == "string":
        norm_a = normalize_string(
            val_a,
            whitespace=rule.normalize_whitespace,
            case=rule.normalize_case,
        )
        norm_b = normalize_string(
            val_b,
            whitespace=rule.normalize_whitespace,
            case=rule.normalize_case,
        )
        if norm_a == norm_b:
            return None
        return Detail(
            field_name=field_name,
            detail_type="value_mismatch",
            dataset_a_value=val_a,
            dataset_b_value=val_b,
            difference_description="String values differ after normalization",
        )

    if cmp_type == "number":
        num_a = parse_number(val_a)
        num_b = parse_number(val_b)
        if num_a is None or num_b is None:
            return _invalid_parse_detail(field_name, "number", val_a, val_b, num_a is None, num_b is None)
        tolerance = rule.numeric_tolerance if rule.numeric_tolerance is not None else Decimal("0")
        with localcontext() as ctx:
            ctx.prec = 100
            diff = num_b - num_a
            if abs(diff) <= tolerance:
                return None
        return Detail(
            field_name=field_name,
            detail_type="value_mismatch",
            dataset_a_value=val_a,
            dataset_b_value=val_b,
            difference_description=(
                f"B - A = {format_canonical_decimal(diff)}; "
                f"tolerance {format_canonical_decimal(tolerance)}"
            ),
        )

    if cmp_type == "date":
        dt_a = parse_date(val_a, rule.date_formats)
        dt_b = parse_date(val_b, rule.date_formats)
        if dt_a is None or dt_b is None:
            return _invalid_parse_detail(field_name, "date", val_a, val_b, dt_a is None, dt_b is None)
        if dt_a == dt_b:
            return None
        return Detail(
            field_name=field_name,
            detail_type="value_mismatch",
            dataset_a_value=val_a,
            dataset_b_value=val_b,
            difference_description=(
                f"Dates differ: A = {format_canonical_datetime(dt_a)}; "
                f"B = {format_canonical_datetime(dt_b)}"
            ),
        )

    # cmp_type == "boolean"
    bool_a = parse_boolean(val_a)
    bool_b = parse_boolean(val_b)
    if bool_a is None or bool_b is None:
        return _invalid_parse_detail(field_name, "boolean", val_a, val_b, bool_a is None, bool_b is None)
    if bool_a == bool_b:
        return None
    return Detail(
        field_name=field_name,
        detail_type="value_mismatch",
        dataset_a_value=val_a,
        dataset_b_value=val_b,
        difference_description="Boolean values differ",
    )


def _invalid_parse_detail(
    field_name: str,
    type_label: str,
    raw_a: str | None,
    raw_b: str | None,
    bad_a: bool,
    bad_b: bool,
) -> Detail:
    if bad_a and bad_b:
        desc = f"Expected a valid {type_label} in Dataset A and Dataset B"
    elif bad_a:
        desc = f"Expected a valid {type_label} in Dataset A"
    else:
        desc = f"Expected a valid {type_label} in Dataset B"
    return Detail(
        field_name=field_name,
        detail_type="invalid_value",
        dataset_a_value=_raw_or_none(raw_a),
        dataset_b_value=_raw_or_none(raw_b),
        difference_description=desc,
    )


def compare_paired_record(
    row_a: Mapping[str, str | None],
    row_b: Mapping[str, str | None],
    config: EngineConfig,
) -> tuple[str, tuple[Detail, ...]]:
    """Compare one paired record across all mapped non-key fields in position order.

    Returns ``(classification, details)`` where classification is one of
    ``'invalid'``, ``'mismatched'``, or ``'matched'``.
    """

    invalid_details: list[Detail] = []
    mismatch_details: list[Detail] = []

    for rule in config.fields:
        if rule.is_key:
            continue
        detail = _compare_single_field(
            rule,
            row_a.get(rule.dataset_a_column),
            row_b.get(rule.dataset_b_column),
        )
        if detail is None:
            continue
        if detail.detail_type == "invalid_value":
            invalid_details.append(detail)
        else:
            mismatch_details.append(detail)

    if invalid_details:
        return "invalid", tuple(invalid_details)
    if mismatch_details:
        return "mismatched", tuple(mismatch_details)
    return "matched", ()
