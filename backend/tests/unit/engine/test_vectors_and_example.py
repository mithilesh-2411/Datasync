"""Complete Phase 7 engine test suite: ENG-01..ENG-35, §10 worked example,
import-purity check, config validation, and seeded randomized property tests."""

from __future__ import annotations

import ast
import copy
import random
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from app.engine import EngineConfig, EngineConfigError, FieldRule, reconcile
from app.engine.normalization import compute_record_key_hash

ENGINE_DIR = Path(__file__).resolve().parents[3] / "app" / "engine"

_FORBIDDEN_IMPORTS = frozenset(
    {
        "fastapi",
        "starlette",
        "sqlalchemy",
        "alembic",
        "pandas",
        "openpyxl",
        "pymysql",
        "httpx",
        "requests",
        "urllib",
        "socket",
        "pathlib",
        "shutil",
        "subprocess",
        "tempfile",
        "os",
        "io",
    }
)


def _simple_config(
    *,
    cmp_type: str = "string",
    norm_ws: bool = True,
    norm_case: bool = False,
    is_required: bool = False,
    tolerance: str | None = None,
    date_formats: list[str] | None = None,
    key_ws: bool = True,
    key_case: bool = False,
) -> dict:
    return {
        "schema_version": 1,
        "key_fields": ["id"],
        "fields": [
            {
                "position": 1,
                "dataset_a_column": "id",
                "dataset_b_column": "id",
                "is_key": True,
                "comparison_type": "string",
                "normalize_whitespace": key_ws,
                "normalize_case": key_case,
            },
            {
                "position": 2,
                "dataset_a_column": "val",
                "dataset_b_column": "val",
                "is_key": False,
                "comparison_type": cmp_type,
                "normalize_whitespace": norm_ws,
                "normalize_case": norm_case,
                "is_required": is_required,
                "numeric_tolerance": tolerance,
                "date_formats": date_formats,
            },
        ],
    }


def test_engine_package_stays_pure() -> None:
    py_files = list(ENGINE_DIR.glob("*.py"))
    assert len(py_files) == 6
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in _FORBIDDEN_IMPORTS, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in _FORBIDDEN_IMPORTS, f"{path.name} imports from {node.module}"
                if node.module.startswith("app."):
                    assert node.module.startswith("app.engine"), f"{path.name} imports {node.module}"


def test_eng01_to_eng06_strings_and_missing() -> None:
    # ENG-01
    o1 = reconcile([{"id": "E1", "val": "IT"}], [{"id": "E1", "val": "IT"}], _simple_config())
    assert o1.stats.matched_count == 1 and o1.stats.success_rate == Decimal("100.00")
    assert o1.results[0].details == ()

    # ENG-02
    o2 = reconcile([{"id": "A1", "val": "x"}], [{"id": "B1", "val": "y"}], _simple_config())
    by_key = {r.record_key: r for r in o2.results}
    assert by_key["A1"].classification == "missing_in_b"
    assert by_key["A1"].row_numbers_a == (1,) and by_key["A1"].row_numbers_b is None
    assert by_key["B1"].classification == "missing_in_a"
    assert by_key["B1"].row_numbers_a is None and by_key["B1"].row_numbers_b == (1,)

    # ENG-03
    o3 = reconcile([{"id": "E1", "val": "IT"}], [{"id": "E1", "val": "HR"}], _simple_config())
    assert o3.results[0].classification == "mismatched"
    d3 = o3.results[0].details[0]
    assert d3.detail_type == "value_mismatch" and d3.dataset_a_value == "IT" and d3.dataset_b_value == "HR"

    # ENG-04: whitespace + case on
    o4 = reconcile(
        [{"id": "E1", "val": "  Alice   Smith "}],
        [{"id": "E1", "val": "alice smith"}],
        _simple_config(norm_ws=True, norm_case=True),
    )
    assert o4.results[0].classification == "matched"

    # ENG-05: whitespace off
    o5 = reconcile(
        [{"id": "E1", "val": "  Alice   Smith "}],
        [{"id": "E1", "val": "alice smith"}],
        _simple_config(norm_ws=False, norm_case=True),
    )
    assert o5.results[0].classification == "mismatched"

    # ENG-06: case off
    o6 = reconcile(
        [{"id": "E1", "val": "  Alice   Smith "}],
        [{"id": "E1", "val": "alice smith"}],
        _simple_config(norm_ws=True, norm_case=False),
    )
    assert o6.results[0].classification == "mismatched"


def test_eng07_to_eng10_and_eng35_numbers() -> None:
    # ENG-07 (inclusive tolerance)
    o7 = reconcile([{"id": "1", "val": "100.00"}], [{"id": "1", "val": "100.01"}], _simple_config(cmp_type="number", tolerance="0.01"))
    assert o7.results[0].classification == "matched"

    # ENG-08
    o8 = reconcile([{"id": "1", "val": "100.00"}], [{"id": "1", "val": "100.02"}], _simple_config(cmp_type="number", tolerance="0.01"))
    assert o8.results[0].classification == "mismatched"
    assert o8.results[0].details[0].difference_description == "B - A = 0.02; tolerance 0.01"

    # ENG-09
    o9 = reconcile([{"id": "1", "val": "10.0"}], [{"id": "1", "val": "10.00"}], _simple_config(cmp_type="number", tolerance="0"))
    assert o9.results[0].classification == "matched"

    # ENG-10
    for bad in ("50,000", "$500", "12%", "1 000", "NaN", "N/A"):
        o10 = reconcile([{"id": "1", "val": bad}], [{"id": "1", "val": "500"}], _simple_config(cmp_type="number"))
        assert o10.results[0].classification == "invalid"
        assert o10.results[0].details[0].detail_type == "invalid_value"

    # ENG-35
    o35a = reconcile([{"id": "1", "val": "-10.50"}], [{"id": "1", "val": "-10.50"}], _simple_config(cmp_type="number", tolerance="0.01"))
    o35b = reconcile([{"id": "1", "val": "-10.50"}], [{"id": "1", "val": "-10.49"}], _simple_config(cmp_type="number", tolerance="0.01"))
    assert o35a.results[0].classification == "matched"
    assert o35b.results[0].classification == "matched"


def test_eng11_to_eng16_and_eng34_dates_and_booleans() -> None:
    # ENG-11
    o11 = reconcile([{"id": "1", "val": "31/01/2026"}], [{"id": "1", "val": "2026-01-31"}], _simple_config(cmp_type="date", date_formats=["%d/%m/%Y"]))
    assert o11.results[0].classification == "matched"

    # ENG-12
    o12 = reconcile([{"id": "1", "val": "2026-01-31"}], [{"id": "1", "val": "2026-01-31T00:00:00Z"}], _simple_config(cmp_type="date"))
    assert o12.results[0].classification == "matched"

    # ENG-13
    o13 = reconcile([{"id": "1", "val": "2026-01-31T02:00:00+02:00"}], [{"id": "1", "val": "2026-01-31T00:00:00Z"}], _simple_config(cmp_type="date"))
    assert o13.results[0].classification == "matched"

    # Date mismatch description
    od = reconcile([{"id": "1", "val": "2026-01-31"}], [{"id": "1", "val": "2026-02-01"}], _simple_config(cmp_type="date"))
    assert od.results[0].details[0].difference_description == "Dates differ: A = 2026-01-31T00:00:00Z; B = 2026-02-01T00:00:00Z"

    # ENG-14 & ENG-34
    o14 = reconcile([{"id": "1", "val": "2026-02-30"}], [{"id": "1", "val": "2026-01-01"}], _simple_config(cmp_type="date"))
    assert o14.results[0].classification == "invalid"
    o34 = reconcile([{"id": "1", "val": "2026-13-40"}], [{"id": "1", "val": "2026-01-01"}], _simple_config(cmp_type="date", date_formats=["%d/%m/%Y"]))
    assert o34.results[0].classification == "invalid"

    # ENG-15
    o15a = reconcile([{"id": "1", "val": "YES"}], [{"id": "1", "val": "1"}], _simple_config(cmp_type="boolean"))
    o15b = reconcile([{"id": "1", "val": "no"}], [{"id": "1", "val": "false"}], _simple_config(cmp_type="boolean"))
    assert o15a.results[0].classification == "matched"
    assert o15b.results[0].classification == "matched"

    # ENG-16
    o16 = reconcile([{"id": "1", "val": "maybe"}], [{"id": "1", "val": "true"}], _simple_config(cmp_type="boolean"))
    assert o16.results[0].classification == "invalid"


def test_eng17_to_eng26_empty_duplicates_precedence_and_keys() -> None:
    # ENG-17
    o17a = reconcile([{"id": "1", "val": ""}], [{"id": "1", "val": "x"}], _simple_config(is_required=False))
    o17b = reconcile([{"id": "1", "val": "x"}], [{"id": "1", "val": None}], _simple_config(is_required=False))
    assert o17a.results[0].details[0].difference_description == "Value is empty in Dataset A"
    assert o17a.results[0].details[0].dataset_a_value is None
    assert o17b.results[0].details[0].difference_description == "Value is empty in Dataset B"

    # ENG-18
    o18 = reconcile([{"id": "1", "val": "   "}], [{"id": "1", "val": None}], _simple_config(is_required=False))
    assert o18.results[0].classification == "matched"

    # ENG-19
    o19a = reconcile([{"id": "1", "val": ""}], [{"id": "1", "val": "x"}], _simple_config(is_required=True))
    o19b = reconcile([{"id": "1", "val": ""}], [{"id": "1", "val": ""}], _simple_config(is_required=True))
    assert o19a.results[0].classification == "invalid"
    assert o19a.results[0].details[0].difference_description == "Required value is empty in Dataset A"
    assert o19b.results[0].details[0].difference_description == "Required value is empty in Dataset A and Dataset B"

    # ENG-20
    o20 = reconcile(
        [{"id": "E01", "val": "a"}, {"id": "E01", "val": "b"}],
        [{"id": "E01", "val": "a"}],
        _simple_config(),
    )
    assert o20.results[0].classification == "duplicate"
    assert o20.results[0].row_numbers_a == (1, 2)
    assert o20.results[0].details[0].detail_type == "duplicate_key"

    # ENG-21
    o21 = reconcile([{"id": "E01", "val": "a"}, {"id": "E01", "val": "a"}], [], _simple_config())
    assert o21.results[0].classification == "duplicate"
    assert o21.results[0].details[0].difference_description == "Key appears 2 time(s) in Dataset A (rows 1, 2) and 0 time(s) in Dataset B"

    # ENG-22: invalid overrides mismatch; only invalid details emitted
    cfg22 = {
        "schema_version": 1,
        "key_fields": ["id"],
        "fields": [
            {"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
            {"position": 2, "dataset_a_column": "num", "dataset_b_column": "num", "comparison_type": "number"},
            {"position": 3, "dataset_a_column": "dept", "dataset_b_column": "dept", "comparison_type": "string"},
        ],
    }
    o22 = reconcile([{"id": "1", "num": "bad", "dept": "IT"}], [{"id": "1", "num": "10", "dept": "HR"}], cfg22)
    assert o22.results[0].classification == "invalid"
    assert [d.detail_type for d in o22.results[0].details] == ["invalid_value"]

    # ENG-23: blank key on A and B never paired
    o23 = reconcile([{"id": "", "val": "same"}], [{"id": " ", "val": "same"}], _simple_config())
    assert len(o23.results) == 2
    assert all(r.classification == "invalid" and r.record_key is None and r.record_key_hash is None for r in o23.results)

    # ENG-24: composite key
    cfg24 = {
        "schema_version": 1,
        "key_fields": ["acct", "dt", "seq"],
        "fields": [
            {"position": 1, "dataset_a_column": "acct", "dataset_b_column": "acct", "is_key": True, "comparison_type": "string"},
            {"position": 2, "dataset_a_column": "dt", "dataset_b_column": "dt", "is_key": True, "comparison_type": "string"},
            {"position": 3, "dataset_a_column": "seq", "dataset_b_column": "seq", "is_key": True, "comparison_type": "string"},
            {"position": 4, "dataset_a_column": "amt", "dataset_b_column": "amt", "comparison_type": "number"},
        ],
    }
    o24 = reconcile(
        [{"acct": "  A1 ", "dt": "2026-01-01", "seq": "01", "amt": "10"}],
        [{"acct": "A1", "dt": "2026-01-01", "seq": "01", "amt": "10"}],
        cfg24,
    )
    assert o24.results[0].classification == "matched"
    assert o24.results[0].record_key == "A1 | 2026-01-01 | 01"
    assert o24.results[0].record_key_hash == compute_record_key_hash(("A1", "2026-01-01", "01"))

    # ENG-25: leading zeros preserved as string keys
    o25 = reconcile([{"id": "001", "val": "x"}], [{"id": "1", "val": "x"}], _simple_config())
    assert {r.record_key: r.classification for r in o25.results} == {"001": "missing_in_b", "1": "missing_in_a"}

    # ENG-26: unmapped column ignored
    o26 = reconcile(
        [{"id": "1", "val": "x", "extra": "one"}],
        [{"id": "1", "val": "x", "extra": "two"}],
        _simple_config(),
    )
    assert o26.results[0].classification == "matched"


def test_eng27_to_eng33_immutability_determinism_unprocessed_and_stats() -> None:
    # ENG-27 & ENG-28
    rows_a = [{"id": "1", "val": "  Alpha "}, {"id": "2", "val": "Beta"}]
    rows_b = [{"id": "1", "val": "Alpha"}, {"id": "3", "val": "Gamma"}]
    cfg = _simple_config()
    snap_a, snap_b, snap_cfg = copy.deepcopy(rows_a), copy.deepcopy(rows_b), copy.deepcopy(cfg)
    r1 = reconcile(rows_a, rows_b, cfg)
    r2 = reconcile(rows_a, rows_b, cfg)
    assert rows_a == snap_a and rows_b == snap_b and cfg == snap_cfg
    assert r1 == r2

    # ENG-29: injected unexpected exception marks only that group unprocessed
    with patch("app.engine.pipeline.compare_paired_record", side_effect=RuntimeError("boom")):
        o29 = reconcile([{"id": "1", "val": "a"}, {"id": "2", "val": "b"}], [{"id": "1", "val": "a"}], _simple_config())
    by_k = {r.record_key: r for r in o29.results}
    assert by_k["1"].classification == "unprocessed"
    assert by_k["1"].details[0].detail_type == "unprocessed"
    assert by_k["2"].classification == "missing_in_b"
    assert o29.stats.unprocessed_count == 1

    # ENG-30: missing column
    with pytest.raises(EngineConfigError):
        reconcile([{"id": "1"}], [{"id": "1", "val": "x"}], _simple_config())

    # ENG-31 & ENG-32: success_rate ROUND_HALF_UP (2/3 -> 66.67)
    o32 = reconcile(
        [{"id": "1", "val": "a"}, {"id": "2", "val": "b"}, {"id": "3", "val": "c"}],
        [{"id": "1", "val": "a"}, {"id": "2", "val": "b"}, {"id": "3", "val": "z"}],
        _simple_config(),
    )
    assert o32.stats.success_rate == Decimal("66.67")

    # ENG-33: empty row lists
    o33 = reconcile([], [], _simple_config())
    assert o33.stats.result_count == 0 and o33.stats.success_rate is None


def test_section10_worked_example_exact_match() -> None:
    config = {
        "schema_version": 1,
        "key_fields": ["employee_id"],
        "fields": [
            {"position": 1, "dataset_a_column": "employee_id", "dataset_b_column": "emp_id", "is_key": True, "comparison_type": "string", "normalize_whitespace": True, "normalize_case": False},
            {"position": 2, "dataset_a_column": "employee_name", "dataset_b_column": "name", "is_key": False, "comparison_type": "string", "normalize_whitespace": True, "normalize_case": True, "is_required": False},
            {"position": 3, "dataset_a_column": "department", "dataset_b_column": "department_name", "is_key": False, "comparison_type": "string", "normalize_whitespace": True, "normalize_case": False, "is_required": False},
            {"position": 4, "dataset_a_column": "salary", "dataset_b_column": "monthly_salary", "is_key": False, "comparison_type": "number", "is_required": True, "numeric_tolerance": "0.01"},
            {"position": 5, "dataset_a_column": "hire_date", "dataset_b_column": "joining_date", "is_key": False, "comparison_type": "date", "is_required": False, "date_formats": ["%d/%m/%Y"]},
        ],
    }

    rows_a = [
        {"employee_id": "E001", "employee_name": "Alice Smith", "department": "Finance", "salary": "50000.00", "hire_date": "31/01/2026"},
        {"employee_id": "E002", "employee_name": "Bob Jones", "department": "HR", "salary": "42000.00", "hire_date": "15/03/2025"},
        {"employee_id": "E003", "employee_name": "Carol Lee", "department": "IT", "salary": "55000.00", "hire_date": "01/07/2024"},
        {"employee_id": "E004", "employee_name": "Dan Patel", "department": "Sales", "salary": "48000.00", "hire_date": "10/10/2023"},
        {"employee_id": "E005", "employee_name": "Eve Kim", "department": "Finance", "salary": "61000.50", "hire_date": "05/05/2022"},
        {"employee_id": "E006", "employee_name": "Frank Ng", "department": "Ops", "salary": "39000.00", "hire_date": "12/12/2021"},
        {"employee_id": "E007", "employee_name": "Grace Hall", "department": "HR", "salary": "45000.00", "hire_date": "03/03/2023"},
        {"employee_id": "E007", "employee_name": "Grace Hall", "department": "HR", "salary": "45000.00", "hire_date": "03/03/2023"},
        {"employee_id": "E008", "employee_name": "Henry Ford", "department": "IT", "salary": "not-a-number", "hire_date": "01/01/2020"},
        {"employee_id": "", "employee_name": "No Key", "department": "Sales", "salary": "30000.00", "hire_date": "01/01/2021"},
        {"employee_id": "E009", "employee_name": "Ivy Chen", "department": "Finance", "salary": "52000.00", "hire_date": "09/09/2024"},
        {"employee_id": "E010", "employee_name": "Jack Ma", "department": "Sales", "salary": "", "hire_date": "02/02/2022"},
    ]

    rows_b = [
        {"emp_id": "E001", "name": "  alice   smith ", "department_name": "Finance", "monthly_salary": "50000.00", "joining_date": "2026-01-31"},
        {"emp_id": "E002", "name": "Bob Jones", "department_name": "HR", "monthly_salary": "42000.01", "joining_date": "2025-03-15"},
        {"emp_id": "E003", "name": "Carol Lee", "department_name": "IT", "monthly_salary": "55001.00", "joining_date": "2024-07-01"},
        {"emp_id": "E004", "name": "Dan Patel", "department_name": "Sales", "monthly_salary": "48000.00", "joining_date": "2023-10-10"},
        {"emp_id": "E005", "name": "Eve Kim", "department_name": "Finance", "monthly_salary": "61000.49", "joining_date": "05/05/2022"},
        {"emp_id": "E006", "name": "Frank Ng", "department_name": "Ops", "monthly_salary": "39000.00", "joining_date": "12/12/2021"},
        {"emp_id": "E007", "name": "Grace Hall", "department_name": "HR", "monthly_salary": "45000.00", "joining_date": "03/03/2023"},
        {"emp_id": "E007", "name": "Grace Hall", "department_name": "HR", "monthly_salary": "45000.00", "joining_date": "03/03/2023"},
        {"emp_id": "E011", "name": "Kim Possible", "department_name": "IT", "monthly_salary": "70000.00", "joining_date": "01/06/2021"},
        {"emp_id": "E009", "name": "Ivy Chen", "department_name": "finance", "monthly_salary": "52000.00", "joining_date": "09/09/2024"},
        {"emp_id": "E010", "name": "Jack Ma", "department_name": "Sales", "monthly_salary": "55000.00", "joining_date": "02/02/2022"},
        {"emp_id": "E012", "name": "Leo Wong", "department_name": "IT", "monthly_salary": "60000.00", "joining_date": "not-a-date"},
        {"emp_id": "E013", "name": "Mia Park", "department_name": "Ops", "monthly_salary": "41000.00", "joining_date": "04/04/2020"},
    ]

    outcome = reconcile(rows_a, rows_b, config)
    assert outcome.rows_a == 12
    assert outcome.rows_b == 13
    assert outcome.stats.result_count == 14
    assert outcome.stats.matched_count == 5
    assert outcome.stats.mismatched_count == 2
    assert outcome.stats.missing_in_a_count == 3
    assert outcome.stats.missing_in_b_count == 1
    assert outcome.stats.duplicate_count == 1
    assert outcome.stats.invalid_count == 2
    assert outcome.stats.unprocessed_count == 0
    assert outcome.stats.success_rate == Decimal("35.71")

    expected = [
        ("E001", "matched", (1,), (1,)),
        ("E002", "matched", (2,), (2,)),
        ("E003", "mismatched", (3,), (3,)),
        ("E004", "matched", (4,), (4,)),
        ("E005", "matched", (5,), (5,)),
        ("E006", "matched", (6,), (6,)),
        ("E007", "duplicate", (7, 8), (7, 8)),
        ("E008", "missing_in_b", (9,), None),
        ("E009", "mismatched", (11,), (10,)),
        ("E010", "invalid", (12,), (11,)),
        ("E011", "missing_in_a", None, (9,)),
        ("E012", "missing_in_a", None, (12,)),
        ("E013", "missing_in_a", None, (13,)),
        (None, "invalid", (10,), None),
    ]
    actual = [(r.record_key, r.classification, r.row_numbers_a, r.row_numbers_b) for r in outcome.results]
    assert actual == expected

    # Spot-check verbatim detail descriptions from §10.4
    assert outcome.results[2].details[0].difference_description == "B - A = 1; tolerance 0.01"
    assert outcome.results[6].details[0].difference_description == (
        "Key appears 2 time(s) in Dataset A (rows 7, 8) and 2 time(s) in Dataset B (rows 7, 8)"
    )
    assert outcome.results[8].details[0].difference_description == "String values differ after normalization"
    assert outcome.results[9].details[0].difference_description == "Required value is empty in Dataset A"
    assert outcome.results[13].details[0].difference_description == "Business key component is empty in Dataset A"


def test_config_validation_rejects_invalid_configurations() -> None:
    bad_configs = [
        {"schema_version": 2, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}]},
        {"schema_version": 1, "key_fields": [], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": False, "comparison_type": "string"}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "number"}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string", "numeric_tolerance": "0.1"}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}, {"position": 2, "dataset_a_column": "n", "dataset_b_column": "n", "comparison_type": "number", "numeric_tolerance": "-1"}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}, {"position": 2, "dataset_a_column": "d", "dataset_b_column": "d", "comparison_type": "date", "date_formats": ["%Q"]}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}, {"position": 2, "dataset_a_column": "d", "dataset_b_column": "d", "comparison_type": "date", "date_formats": ["%Y%"]}]},
        {"schema_version": 1, "key_fields": ["id"], "fields": [{"position": 1, "dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}, {"position": 3, "dataset_a_column": "x", "dataset_b_column": "x", "comparison_type": "string"}]},
    ]
    for bad in bad_configs:
        with pytest.raises(EngineConfigError):
            reconcile([], [], bad)


def test_seeded_randomized_invariants_property() -> None:
    rng = random.Random(20261224)
    cfg = EngineConfig(
        schema_version=1,
        key_fields=("k",),
        fields=(
            FieldRule(position=1, dataset_a_column="k", dataset_b_column="k", comparison_type="string", is_key=True),
            FieldRule(position=2, dataset_a_column="amount", dataset_b_column="amount", comparison_type="number", numeric_tolerance=Decimal("0.01")),
            FieldRule(position=3, dataset_a_column="flag", dataset_b_column="flag", comparison_type="boolean"),
        ),
    )
    keys = ["", " ", "001", "1", "A", " a ", "B", "C", "D"]
    amounts = ["", "10", "10.00", "10.01", "10.05", "bad", "-5.00"]
    flags = ["", "true", "YES", "1", "false", "no", "0", "maybe"]

    for _ in range(50):
        rows_a = [{"k": rng.choice(keys), "amount": rng.choice(amounts), "flag": rng.choice(flags)} for _ in range(rng.randint(0, 30))]
        rows_b = [{"k": rng.choice(keys), "amount": rng.choice(amounts), "flag": rng.choice(flags)} for _ in range(rng.randint(0, 30))]
        copy_a, copy_b = copy.deepcopy(rows_a), copy.deepcopy(rows_b)
        out1 = reconcile(rows_a, rows_b, cfg)
        out2 = reconcile(rows_a, rows_b, cfg)
        assert out1 == out2
        assert rows_a == copy_a and rows_b == copy_b
        assert sum(len(r.row_numbers_a or ()) for r in out1.results) == len(rows_a)
        assert sum(len(r.row_numbers_b or ()) for r in out1.results) == len(rows_b)
