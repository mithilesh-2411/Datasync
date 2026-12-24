"""Phase 6 unit and integration tests: storage, CSV/XLSX parsing, profiling, and dataset API."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

import app.models  # noqa: F401
from app.core.auth import ORG_HEADER_NAME
from app.core.config import Settings
from app.core.deps import get_db
from app.core.enums import MemberRole
from app.core.errors import ErrorCode
from app.core.rate_limit import (
    RateLimiter,
    RateLimitResult,
    align_window_start,
    compute_retry_after_seconds,
    hash_rate_limit_key,
)
from app.db.base import Base
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import RateLimitCounter, RevokedToken
from app.models.datasets import Dataset, DatasetColumn
from app.models.identity import Organization, OrganizationMember, User
from app.models.reconciliation import ReconciliationJob
from app.processing.storage import LocalFileStorage, StoragePathError, compute_file_sha256

STRONG_SECRET = "k9!mP2vL8qR5xZ1wN4bT7yC3hF6dJ0AbCdEf"
STRONG_PW = "Correct-Horse-7-Battery!"


@compiles(mysql.DATETIME, "sqlite")
def _compile_mysql_datetime(type_, compiler, **kw):  # pragma: no cover
    return "DATETIME"


@compiles(mysql.CHAR, "sqlite")
def _compile_mysql_char(type_, compiler, **kw):  # pragma: no cover
    return f"CHAR({type_.length})"


@compiles(mysql.TINYINT, "sqlite")
def _compile_mysql_tinyint(type_, compiler, **kw):  # pragma: no cover
    return "INTEGER"


@compiles(mysql.MEDIUMTEXT, "sqlite")
def _compile_mysql_mediumtext(type_, compiler, **kw):  # pragma: no cover
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_sqlite_bigint(type_, compiler, **kw):  # pragma: no cover
    return "INTEGER"


@compiles(TextClause, "sqlite")
def _compile_sqlite_text_clause(element, compiler, **kw):  # pragma: no cover
    if element.text == "CURRENT_TIMESTAMP(6)":
        return "CURRENT_TIMESTAMP"
    return compiler.visit_textclause(element, **kw)


def _sqlite_check_and_increment(self, db: Session, *, rule, identifier: str) -> RateLimitResult:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    window_start = align_window_start(now, rule.window_seconds)
    key_hash = hash_rate_limit_key(identifier, bucket=rule.bucket, secret_key=self._secret_key)
    row = db.execute(
        select(RateLimitCounter).where(
            RateLimitCounter.key_hash == key_hash,
            RateLimitCounter.bucket == rule.bucket,
            RateLimitCounter.window_start == window_start,
        )
    ).scalar_one_or_none()
    if row is None:
        row = RateLimitCounter(
            key_hash=key_hash,
            bucket=rule.bucket,
            window_start=window_start,
            attempt_count=1,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
    else:
        row.attempt_count += 1
        row.updated_at = now
        db.flush()
    allowed = row.attempt_count <= rule.limit
    retry_after = 0 if allowed else compute_retry_after_seconds(now, window_start, rule.window_seconds)
    return RateLimitResult(
        allowed=allowed,
        bucket=rule.bucket,
        limit=rule.limit,
        current_count=row.attempt_count,
        remaining=max(0, rule.limit - row.attempt_count),
        window_start=window_start,
        retry_after_seconds=retry_after,
    )


def _make_xlsx_bytes(*, with_macro: bool = False, extra_sheet: bool = True) -> bytes:
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Employees"
    ws.append(["emp_id", "name", "salary", "active", "joined", "notes"])
    ws.append(["00101", "Alice", 50000.5, True, date(2025, 1, 15), None])
    ws.append(["00102", "Bob", 60000, False, date(2025, 2, 1), ""])
    ws.append(["00101", "Alice", 50000.5, True, date(2025, 1, 15), None])
    if extra_sheet:
        ws2 = wb.create_sheet("IgnoredSheet")
        ws2.append(["x"])
        ws2.append(["should-not-be-read"])
    wb.save(buf)
    wb.close()

    if not with_macro:
        return buf.getvalue()

    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue()), "r") as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("xl/vbaProject.bin", b"FAKE_MACRO")
    return out.getvalue()


@pytest.fixture()
def env(tmp_path: Path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Organization.__table__,
            OrganizationMember.__table__,
            RevokedToken.__table__,
            RateLimitCounter.__table__,
            AuditLog.__table__,
            Dataset.__table__,
            DatasetColumn.__table__,
            ReconciliationJob.__table__,
        ],
    )
    sf = sessionmaker(bind=engine, class_=Session, autoflush=False, expire_on_commit=False)
    data_dir = tmp_path / "data"
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key=STRONG_SECRET,
        database_url="sqlite://",
        data_dir=data_dir,
        max_upload_size_mb=1,
        max_dataset_rows=50,
        max_dataset_columns=10,
        max_cell_length=100,
        xlsx_max_uncompressed_mb=1,
        rate_limit_upload_per_hour=50,
    )
    app: FastAPI = create_app(settings, configure_app_logging=False)
    app.state.session_factory = sf

    def override_get_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db

    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        yield app, sf, settings, data_dir

    engine.dispose()


def _register_org(client: TestClient, email: str, org_name: str) -> tuple[int, int, dict[str, str]]:
    res = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Uploader User", "email": email, "password": STRONG_PW, "organization_name": org_name},
    )
    assert res.status_code == 201
    user_id = res.json()["user"]["id"]
    org_id = res.json()["memberships"][0]["organization_id"]
    tok = client.post("/api/v1/auth/token", json={"email": email, "password": STRONG_PW}).json()["access_token"]
    client.cookies.clear()
    return user_id, org_id, {"Authorization": f"Bearer {tok}", ORG_HEADER_NAME: str(org_id)}


def test_storage_root_containment_and_sha256(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "root")
    storage.ensure_dirs()

    for bad_key in ("../escape.csv", "/abs/path.csv", "a\\b.csv", "a\x00b.csv", "UPPER/bad.csv", "uploads/../../etc/passwd"):
        with pytest.raises(StoragePathError):
            storage.resolve_key(bad_key)

    tmp_file = storage.create_temp_path(".csv")
    tmp_file.write_text("a,b\n1,2\n", encoding="utf-8")
    expected_sha = compute_file_sha256(tmp_file)
    key = storage.make_dataset_storage_key(1, "csv")
    dest = storage.commit_temp_file(tmp_file, key)
    assert dest.is_file() and not tmp_file.exists()
    assert compute_file_sha256(dest) == expected_sha
    assert storage.delete_key_best_effort(key) is True
    assert storage.delete_key_best_effort(key) is False


def test_csv_upload_profiling_duplicates_preview_update_and_delete(env) -> None:
    app, sf, _settings, data_dir = env
    client = TestClient(app)
    _uid, _org_id, headers = _register_org(client, "alice@a.test", "Org Alpha")

    # UTF-8 BOM + leading zeros + quoted multiline + mixed types + empty col + exact duplicate
    csv_text = (
        "\ufeffemployee_id,employee_name,salary,notes\n"
        '00101,"Alice\nSmith",50000,\n'
        "00102,Bob,not-a-num,\n"
        "00103,Carol,60000,\n"
        '00101,"Alice\nSmith",50000,\n'
    )
    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("hr_export.csv", csv_text.encode("utf-8"), "text/csv")},
        data={"name": "  HR Jan  ", "description": "  Monthly export  "},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    detail = res.json()
    assert "storage_key" not in detail
    assert detail["name"] == "HR Jan"
    assert detail["description"] == "Monthly export"
    assert detail["file_format"] == "csv"
    assert detail["row_count"] == 4
    assert detail["column_count"] == 4
    assert detail["exact_duplicate_group_count"] == 1
    assert detail["exact_duplicate_row_count"] == 1

    cols_by_name = {c["name"]: c for c in detail["columns"]}
    assert cols_by_name["employee_id"]["inferred_type"] == "string"  # leading zeros preserved
    assert cols_by_name["employee_id"]["sample_values"][0] == "00101"
    assert cols_by_name["salary"]["inferred_type"] == "integer"
    assert cols_by_name["notes"]["inferred_type"] == "empty"

    warning_codes = {w["code"] for w in detail["validation_summary"]["warnings"]}
    assert warning_codes == {"mixed_types", "empty_column"}
    assert detail["validation_summary"]["duplicate_samples"] == [{"rows": [1, 4], "count": 2}]

    ds_id = detail["id"]

    # List, filter, search, unknown query param rejection
    r_list = client.get("/api/v1/datasets", params={"q": "hr_export", "file_format": "csv"}, headers=headers)
    assert r_list.status_code == 200 and r_list.json()["total"] == 1
    assert "storage_key" not in r_list.json()["items"][0]
    assert client.get("/api/v1/datasets", params={"bad": "1"}, headers=headers).status_code == 422

    # Preview returns raw stored text and null for empty cells
    r_prev = client.get(f"/api/v1/datasets/{ds_id}/preview", params={"page": 1, "page_size": 2}, headers=headers)
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["total"] == 4 and prev["pages"] == 2
    assert prev["items"][0]["employee_id"] == "00101"
    assert prev["items"][0]["employee_name"] == "Alice\nSmith"
    assert prev["items"][0]["notes"] is None

    # Rename & edit description
    r_patch = client.patch(f"/api/v1/datasets/{ds_id}", json={"name": "HR January Final"}, headers=headers)
    assert r_patch.status_code == 200 and r_patch.json()["name"] == "HR January Final"

    # Guarded deletion blocked when referenced by a job (409 dataset_in_use)
    with sf() as db:
        ds_row = db.get(Dataset, ds_id)
        storage_key = ds_row.storage_key
        job = ReconciliationJob(
            organization_id=ds_row.organization_id,
            name="Ref Job",
            scenario="employee",
            dataset_a_id=ds_id,
            dataset_b_id=ds_id + 999,
            created_by_id=ds_row.uploaded_by_id,
            status="queued",
            config_snapshot={},
            dataset_a_snapshot={},
            dataset_b_snapshot={},
            next_attempt_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(job)
        db.commit()
        blocking_id = job.id

    r_blocked = client.delete(f"/api/v1/datasets/{ds_id}", headers=headers)
    assert r_blocked.status_code == 409
    assert r_blocked.json()["error"]["code"] == ErrorCode.DATASET_IN_USE
    assert str(blocking_id) in r_blocked.json()["error"]["details"][0]["message"]

    # Remove blocking job -> deletion succeeds and removes stored file
    with sf() as db:
        db.delete(db.get(ReconciliationJob, blocking_id))
        db.commit()

    r_del = client.delete(f"/api/v1/datasets/{ds_id}", headers=headers)
    assert r_del.status_code == 204
    assert not (data_dir / storage_key).exists()
    assert client.get(f"/api/v1/datasets/{ds_id}", headers=headers).status_code == 404


def test_xlsx_upload_first_sheet_and_canonical_types(env) -> None:
    app, _sf, _settings, _data_dir = env
    client = TestClient(app)
    _uid, _org_id, headers = _register_org(client, "xlsx@a.test", "XLSX Org")

    data = _make_xlsx_bytes(with_macro=False, extra_sheet=True)
    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("staff.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    detail = res.json()
    assert detail["file_format"] == "xlsx"
    assert detail["sheet_name"] == "Employees"
    assert "First worksheet 'Employees' was used." in detail["validation_summary"]["notes"]
    assert detail["row_count"] == 3
    assert detail["exact_duplicate_group_count"] == 1

    prev = client.get(f"/api/v1/datasets/{detail['id']}/preview", headers=headers).json()
    assert prev["items"][0]["emp_id"] == "00101"
    assert prev["items"][0]["active"] == "true"
    assert prev["items"][0]["joined"] == "2025-01-15T00:00:00Z"
    assert prev["items"][0]["notes"] is None


def test_upload_rejections_leave_no_rows_or_temp_files_and_audit(env) -> None:
    app, sf, settings, data_dir = env
    client = TestClient(app)
    _uid, _org_id, headers = _register_org(client, "reject@a.test", "Reject Org")

    cases = [
        ("bad.txt", b"a,b\n1,2\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("macro.xlsm", _make_xlsx_bytes(with_macro=True), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("empty.csv", b"", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("header_only.csv", b"a,b\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("bad_utf8.csv", b"a,b\n\xff\xfe,1\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("fake_xlsx.xlsx", b"not a zip file", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("fake_csv.csv", _make_xlsx_bytes(), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("macro_inside.xlsx", _make_xlsx_bytes(with_macro=True), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("dup_hdr.csv", b"id,ID\n1,2\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("blank_hdr.csv", b"id,\n1,2\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("ragged.csv", b"a,b\n1,2,3\n", 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("too_many_cols.csv", (",".join(f"c{i}" for i in range(12)) + "\n" + ",".join("1" for _ in range(12))).encode(), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("too_many_rows.csv", ("a\n" + "\n".join(str(i) for i in range(55))).encode(), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("too_long_cell.csv", f"a\n{'x' * 120}\n".encode(), 422, ErrorCode.DATASET_VALIDATION_FAILED),
        ("too_big.csv", b"a\n" + b"x" * (settings.max_upload_size_bytes + 10), 413, ErrorCode.PAYLOAD_TOO_LARGE),
    ]

    for filename, payload, expected_status, expected_code in cases:
        res = client.post(
            "/api/v1/datasets/upload",
            files={"file": (filename, payload, "application/octet-stream")},
            headers=headers,
        )
        assert res.status_code == expected_status, f"{filename}: got {res.status_code} {res.text}"
        assert res.json()["error"]["code"] == expected_code, f"{filename}: {res.json()}"

    with sf() as db:
        assert len(db.scalars(select(Dataset)).all()) == 0
        rejected = db.scalars(select(AuditLog).where(AuditLog.action == "dataset.upload_rejected")).all()
        assert len(rejected) == len(cases)

    # Zero leftover temp or uploaded files
    tmp_dir = data_dir / "tmp"
    if tmp_dir.exists():
        assert list(tmp_dir.iterdir()) == []


def test_dataset_tenant_isolation_and_viewer_rbac(env) -> None:
    app, sf, _settings, data_dir = env
    client = TestClient(app)
    _uid_a, org_a_id, headers_a = _register_org(client, "a@one.test", "Org A")
    _uid_b, _org_b_id, headers_b = _register_org(client, "b@two.test", "Org B")

    upload_res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("data.csv", b"id,val\n1,10\n", "text/csv")},
        headers=headers_a,
    )
    assert upload_res.status_code == 201
    ds_id = upload_res.json()["id"]

    # Org B cannot access Org A's dataset (404 not_found)
    assert client.get(f"/api/v1/datasets/{ds_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{ds_id}/preview", headers=headers_b).status_code == 404
    assert client.patch(f"/api/v1/datasets/{ds_id}", json={"name": "Nope"}, headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=headers_b).status_code == 404

    # Missing stored file on preview returns 500 internal_error without leaking path
    with sf() as db:
        storage_key = db.get(Dataset, ds_id).storage_key
    (data_dir / storage_key).unlink()
    r_missing = client.get(f"/api/v1/datasets/{ds_id}/preview", headers=headers_a)
    assert r_missing.status_code == 500
    assert r_missing.json()["error"]["code"] == ErrorCode.INTERNAL_ERROR
    assert str(data_dir) not in r_missing.json()["error"]["message"]

    # Viewer can read, cannot upload/edit/delete
    with sf() as db:
        m = db.execute(select(OrganizationMember).where(OrganizationMember.organization_id == org_a_id)).scalar_one()
        m.role = MemberRole.VIEWER.value
        db.commit()

    assert client.get("/api/v1/datasets", headers=headers_a).status_code == 200
    assert client.get(f"/api/v1/datasets/{ds_id}", headers=headers_a).status_code == 200
    assert client.post(
        "/api/v1/datasets/upload",
        files={"file": ("v.csv", b"a\n1\n", "text/csv")},
        headers=headers_a,
    ).status_code == 403
    assert client.patch(f"/api/v1/datasets/{ds_id}", json={"name": "Nope"}, headers=headers_a).status_code == 403
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=headers_a).status_code == 403
