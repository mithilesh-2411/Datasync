"""Phase 10 unit and integration tests: CSV/XLSX/PDF reports, D7 cap, lifecycle, and audit logs."""

from __future__ import annotations

import base64
import csv
import io
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select, text
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

import app.models  # noqa: F401
from app.core.auth import ORG_HEADER_NAME
from app.core.config import Settings
from app.core.deps import get_db
from app.core.enums import JobStatus, MemberRole, ReportFormat, ReportStatus, SystemRole
from app.core.errors import ErrorCode
from app.core.rate_limit import (
    RateLimiter,
    RateLimitResult,
    align_window_start,
    compute_retry_after_seconds,
    hash_rate_limit_key,
)
from app.core.security import hash_password
from app.db.base import Base
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import RateLimitCounter, RevokedToken
from app.models.datasets import Dataset, DatasetColumn
from app.models.exceptions import ExceptionComment, ExceptionHistory, ExceptionRecord
from app.models.identity import Organization, OrganizationMember, User
from app.models.mappings import ColumnMapping, ColumnMappingField
from app.models.notifications import NotificationLog
from app.models.reconciliation import (
    ReconciliationDetail,
    ReconciliationJob,
    ReconciliationResult,
)
from app.models.reporting import Report
from app.processing.storage import LocalFileStorage
from app.reporting.sanitization import sanitize_csv_cell, sanitize_spreadsheet_cell
from app.worker.runner import run_once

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


def _make_sqlite_schema(engine) -> None:
    tables = [
        User.__table__,
        Organization.__table__,
        OrganizationMember.__table__,
        RevokedToken.__table__,
        RateLimitCounter.__table__,
        AuditLog.__table__,
        Dataset.__table__,
        DatasetColumn.__table__,
        ColumnMapping.__table__,
        ColumnMappingField.__table__,
        ReconciliationJob.__table__,
        ReconciliationResult.__table__,
        ReconciliationDetail.__table__,
        ExceptionRecord.__table__,
        ExceptionComment.__table__,
        ExceptionHistory.__table__,
        NotificationLog.__table__,
        Report.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE reconciliation_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    organization_id INTEGER NOT NULL,
                    job_id INTEGER NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    worker_id VARCHAR(100) NOT NULL,
                    status VARCHAR(20) NOT NULL,
                    started_at DATETIME NOT NULL,
                    heartbeat_at DATETIME NOT NULL,
                    finished_at DATETIME NULL,
                    failure_reason_code VARCHAR(60) NULL,
                    failure_message VARCHAR(1000) NULL,
                    retry_delay_seconds INTEGER NULL,
                    next_attempt_at DATETIME NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    UNIQUE (job_id, attempt_number)
                )
                """
            )
        )


def _settings(tmp_path: Path, **overrides) -> Settings:
    data = {
        "secret_key": STRONG_SECRET,
        "cookie_secure": False,
        "database_url": "mysql+pymysql://u:p@127.0.0.1:3306/db",
        "data_dir": str(tmp_path / "data"),
        "app_env": "development",
        "report_pdf_max_detail_rows": 500,
    }
    data.update(overrides)
    return Settings(**data)


@pytest.fixture()
def env(tmp_path: Path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    _make_sqlite_schema(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    settings = _settings(tmp_path)
    app = create_app(settings=settings)
    app.state.session_factory = sf

    def _override_db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        with TestClient(app) as client:
            yield client, sf, settings
    engine.dispose()


def _register(client: TestClient, email: str, org_name: str, full_name: str = "Report Admin") -> tuple[int, int, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PW,
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["user"]["id"], body["memberships"][0]["organization_id"], resp.cookies["datasync_csrf"]


def _headers(org_id: int, csrf: str) -> dict[str, str]:
    return {ORG_HEADER_NAME: str(org_id), "X-CSRF-Token": csrf}


def _extract_pdf_text_blobs(pdf_bytes: bytes) -> str:
    """Decompress ASCII85+FlateDecode or FlateDecode streams without extra PDF deps."""

    chunks: list[bytes] = [pdf_bytes]
    start = 0
    while True:
        idx = pdf_bytes.find(b"stream", start)
        if idx == -1:
            break
        stream_start = idx + 6
        if pdf_bytes[stream_start : stream_start + 2] == b"\r\n":
            stream_start += 2
        elif pdf_bytes[stream_start : stream_start + 1] in (b"\n", b"\r"):
            stream_start += 1
        end = pdf_bytes.find(b"endstream", stream_start)
        if end == -1:
            break
        raw = pdf_bytes[stream_start:end].strip()
        decoded = raw
        if decoded.endswith(b"~>"):
            try:
                decoded = base64.a85decode(decoded, adobe=True)
            except Exception:
                pass
        try:
            chunks.append(zlib.decompress(decoded))
        except zlib.error:
            chunks.append(decoded)
        start = end + 9
    return b"\n".join(chunks).decode("latin-1", errors="ignore")


def _seed_completed_job(
    client: TestClient,
    sf: sessionmaker[Session],
    settings: Settings,
    org_id: int,
    csrf: str,
    *,
    name: str,
    csv_a: bytes,
    csv_b: bytes,
    delete_sources_after: bool = False,
) -> int:
    h = _headers(org_id, csrf)
    ds_a = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{name} A"},
        files={"file": ("a.csv", csv_a, "text/csv")},
    ).json()
    ds_b = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{name} B"},
        files={"file": ("b.csv", csv_b, "text/csv")},
    ).json()
    mapping = client.post(
        "/api/v1/mappings",
        headers=h,
        json={
            "name": f"{name} Map",
            "scenario": "employee",
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "note", "dataset_b_column": "note", "comparison_type": "string"},
            ],
        },
    ).json()
    job_id = client.post(
        "/api/v1/reconciliation",
        headers=h,
        json={"name": name, "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    ).json()["id"]

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        j.next_attempt_at = now - timedelta(seconds=1)
        db.commit()
    assert run_once(sf, settings=settings, worker_id="w-rpt", clock=lambda: now) == "completed"

    if delete_sources_after:
        storage = LocalFileStorage(settings.data_dir)
        with sf() as db:
            j = db.get(ReconciliationJob, job_id)
            for snap in (j.dataset_a_snapshot, j.dataset_b_snapshot):
                p = storage.resolve_key(snap["storage_key"])
                if p.exists():
                    p.unlink()
    return job_id


def test_formula_injection_sanitization_helpers() -> None:
    for prefix in ("=", "+", "-", "@", "\t", "\r"):
        assert sanitize_spreadsheet_cell(f"{prefix}SUM(A1:A2)") == f"'{prefix}SUM(A1:A2)"
        assert sanitize_csv_cell(f"{prefix}CMD") == f"'{prefix}CMD"
    assert sanitize_spreadsheet_cell(123) == 123
    assert sanitize_spreadsheet_cell(None) is None
    assert sanitize_csv_cell(True) == "true"
    assert sanitize_csv_cell(None) == ""
    assert sanitize_spreadsheet_cell("normal text") == "normal text"


def test_csv_xlsx_pdf_reports_with_formula_unicode_no_source_dependency(env) -> None:
    client, sf, settings = env
    _uid, org_id, csrf = _register(client, "rpt@example.com", "Report Org")
    h = _headers(org_id, csrf)

    # Includes formula injection, quotes, commas, Unicode, multiline, matched (no details), and missing_in_a.
    csv_a = (
        "id,note\n"
        'K1,"=HYPERLINK(""http://evil"")"\n'
        'K2,"café, line1\nline2"\n'
        "K3,same\n"
        "K4,+1+1\n"
    ).encode("utf-8")
    csv_b = (
        "id,note\n"
        'K1,"@SUM(1,2)"\n'
        'K2,"different, ""quoted"""\n'
        "K3,same\n"
        "K4,-5\n"
        "K5,only-in-b\n"
    ).encode("utf-8")

    # Delete source dataset files after completion to prove reports NEVER touch source files.
    job_id = _seed_completed_job(
        client, sf, settings, org_id, csrf, name="Sanitize Job", csv_a=csv_a, csv_b=csv_b, delete_sources_after=True
    )

    # 1. CSV report
    csv_resp = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "csv"})
    assert csv_resp.status_code == 201, csv_resp.text
    csv_meta = csv_resp.json()
    assert csv_resp.headers["Location"] == f"/api/v1/reports/{csv_meta['id']}"
    assert csv_meta["status"] == ReportStatus.READY.value
    assert csv_meta["row_limit_applied"] is None

    dl_csv = client.get(f"/api/v1/reports/{csv_meta['id']}/download", headers=h)
    assert dl_csv.status_code == 200
    assert dl_csv.headers["content-type"].startswith("text/csv")
    assert dl_csv.headers["x-content-type-options"] == "nosniff"
    rows = list(csv.DictReader(io.StringIO(dl_csv.content.decode("utf-8"))))
    assert len(rows) == 5  # K1, K2, K3 (no-detail matched), K4, K5 (missing_in_a)
    by_key = {r["record_key"]: r for r in rows}
    assert by_key["K1"]["dataset_a_value"].startswith("'=")
    assert by_key["K1"]["dataset_b_value"].startswith("'@")
    assert by_key["K4"]["dataset_a_value"].startswith("'+")
    assert by_key["K4"]["dataset_b_value"].startswith("'-")
    assert "café, line1\nline2" in by_key["K2"]["dataset_a_value"]

    # 2. XLSX report
    xlsx_resp = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "xlsx"})
    assert xlsx_resp.status_code == 201, xlsx_resp.text
    xlsx_meta = xlsx_resp.json()
    dl_xlsx = client.get(f"/api/v1/reports/{xlsx_meta['id']}/download", headers=h)
    assert dl_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(dl_xlsx.content))
    assert wb.sheetnames == ["Summary", "Results", "Details", "Exceptions", "Configuration"]
    det_sheet = wb["Details"]
    det_vals = [list(r) for r in det_sheet.iter_rows(values_only=True)]
    assert any(str(v).startswith("'=") for row in det_vals for v in row if v is not None)
    assert wb["Exceptions"].max_row == 5  # header + 4 non-matched exceptions

    # 3. PDF report (not truncated — well below 500 lines)
    pdf_resp = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "pdf"})
    assert pdf_resp.status_code == 201, pdf_resp.text
    pdf_meta = pdf_resp.json()
    assert pdf_meta["row_limit_applied"] is None
    dl_pdf = client.get(f"/api/v1/reports/{pdf_meta['id']}/download", headers=h)
    assert dl_pdf.status_code == 200
    assert dl_pdf.content.startswith(b"%PDF-")
    pdf_text = _extract_pdf_text_blobs(dl_pdf.content)
    assert "TRUNCATION NOTICE" not in pdf_text


def test_pdf_d7_500_row_cap_and_complete_csv_xlsx_exports(env) -> None:
    client, sf, settings = env
    _uid, org_id, csrf = _register(client, "cap@example.com", "Cap Org")
    h = _headers(org_id, csrf)

    # 505 mismatched rows -> PDF MUST cap at exactly 500 detail lines with explicit notice;
    # CSV & XLSX MUST contain all 505 rows.
    lines_a = ["id,note"] + [f"R{i:04d},valA_{i}" for i in range(505)]
    lines_b = ["id,note"] + [f"R{i:04d},valB_{i}" for i in range(505)]
    job_id = _seed_completed_job(
        client,
        sf,
        settings,
        org_id,
        csrf,
        name="Cap Test Job",
        csv_a="\n".join(lines_a).encode("utf-8"),
        csv_b="\n".join(lines_b).encode("utf-8"),
    )

    pdf_meta = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "pdf"}).json()
    assert pdf_meta["row_limit_applied"] == 500
    pdf_bytes = client.get(f"/api/v1/reports/{pdf_meta['id']}/download", headers=h).content
    pdf_text = _extract_pdf_text_blobs(pdf_bytes)
    assert "TRUNCATION NOTICE" in pdf_text
    assert "500 of 505" in pdf_text

    csv_meta = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "csv"}).json()
    assert csv_meta["row_limit_applied"] is None
    csv_bytes = client.get(f"/api/v1/reports/{csv_meta['id']}/download", headers=h).content
    csv_rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert len(csv_rows) == 505

    xlsx_meta = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "xlsx"}).json()
    assert xlsx_meta["row_limit_applied"] is None
    xlsx_bytes = client.get(f"/api/v1/reports/{xlsx_meta['id']}/download", headers=h).content
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb["Details"].max_row == 506  # header + 505 rows


def test_report_lifecycle_errors_missing_file_rbac_isolation_and_rate_limit(env) -> None:
    client, sf, settings = env
    _admin_id, org_id, csrf = _register(client, "life@example.com", "Life Org")
    h = _headers(org_id, csrf)

    # Non-completed job returns 409 report_requires_completed_job.
    ds_a = client.post("/api/v1/datasets/upload", headers=h, data={"name": "Life A"}, files={"file": ("a.csv", b"id,note\n1,a\n", "text/csv")}).json()
    ds_b = client.post("/api/v1/datasets/upload", headers=h, data={"name": "Life B"}, files={"file": ("b.csv", b"id,note\n1,b\n", "text/csv")}).json()
    m = client.post(
        "/api/v1/mappings",
        headers=h,
        json={"name": "Life Map", "fields": [{"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"}]},
    ).json()
    queued_id = client.post(
        "/api/v1/reconciliation",
        headers=h,
        json={"name": "Queued Job", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": m["id"]},
    ).json()["id"]
    not_done = client.post("/api/v1/reports", headers=h, json={"job_id": queued_id, "format": "csv"})
    assert not_done.status_code == 409
    assert not_done.json()["error"]["code"] == ErrorCode.REPORT_REQUIRES_COMPLETED_JOB

    # Complete the job.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        j = db.get(ReconciliationJob, queued_id)
        j.next_attempt_at = now - timedelta(seconds=1)
        db.commit()
    assert run_once(sf, settings=settings, worker_id="w-life", clock=lambda: now) == "completed"

    # Generator failure creates failed report row + audit + 500 report_generation_failed.
    with patch("app.services.report_service.generate_report_bytes", side_effect=RuntimeError("boom")):
        fail_resp = client.post("/api/v1/reports", headers=h, json={"job_id": queued_id, "format": "csv"})
    assert fail_resp.status_code == 500
    assert fail_resp.json()["error"]["code"] == ErrorCode.REPORT_GENERATION_FAILED
    failed_list = client.get("/api/v1/reports?status=failed", headers=h).json()
    assert failed_list["total"] == 1
    failed_id = failed_list["items"][0]["id"]
    dl_failed = client.get(f"/api/v1/reports/{failed_id}/download", headers=h)
    assert dl_failed.status_code == 409
    assert dl_failed.json()["error"]["code"] == ErrorCode.REPORT_NOT_AVAILABLE

    # Ready report whose file disappears on disk -> 410 report_file_missing + audit.
    ok_rpt = client.post("/api/v1/reports", headers=h, json={"job_id": queued_id, "format": "csv"}).json()
    storage = LocalFileStorage(settings.data_dir)
    with sf() as db:
        r_row = db.get(Report, ok_rpt["id"])
        storage.resolve_key(r_row.storage_key).unlink()
    gone = client.get(f"/api/v1/reports/{ok_rpt['id']}/download", headers=h)
    assert gone.status_code == 410
    assert gone.json()["error"]["code"] == ErrorCode.REPORT_FILE_MISSING

    # Filters and unknown query param rejection.
    assert client.get("/api/v1/reports?format=csv&job_status=completed", headers=h).json()["total"] == 2
    assert client.get("/api/v1/reports?bogus=1", headers=h).status_code == 422

    # Rate limit exceeded -> 429 + audit.
    denied = RateLimitResult(False, "report_user", 60, 61, 0, now, 30)
    with patch.object(RateLimiter, "check_and_increment", return_value=denied):
        rl = client.post("/api/v1/reports", headers=h, json={"job_id": queued_id, "format": "csv"})
    assert rl.status_code == 429
    assert rl.headers.get("Retry-After") == "30"

    # Cross-tenant isolation: Org B cannot read or download Org A's report.
    _b_uid, org_b, csrf_b = _register(client, "other_rpt@example.com", "Other Rpt Org")
    hb = _headers(org_b, csrf_b)
    assert client.get(f"/api/v1/reports/{ok_rpt['id']}", headers=hb).status_code == 404
    assert client.get(f"/api/v1/reports/{ok_rpt['id']}/download", headers=hb).status_code == 404

    # Viewer RBAC: can list/get, cannot generate (403).
    with sf() as db:
        v = User(
            email="viewer_rpt@example.com",
            full_name="Rpt Viewer",
            password_hash=hash_password(STRONG_PW),
            system_role="user",
            is_active=True,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(v)
        db.flush()
        db.add(OrganizationMember(organization_id=org_id, user_id=v.id, role=MemberRole.VIEWER.value, created_at=now))
        db.commit()
    lv = client.post("/api/v1/auth/login", json={"email": "viewer_rpt@example.com", "password": STRONG_PW})
    hv = _headers(org_id, lv.cookies["datasync_csrf"])
    assert client.get("/api/v1/reports", headers=hv).status_code == 200
    assert client.post("/api/v1/reports", headers=hv, json={"job_id": queued_id, "format": "csv"}).status_code == 403


def test_audit_logs_rbac_scopes_filters_escaping_and_append_only(env) -> None:
    client, sf, _settings_obj = env
    _admin_a, org_a, csrf_a = _register(client, "aud_a@example.com", "Audit Org A")
    h_a = _headers(org_a, csrf_a)

    # Admin can view org audit logs, but CANNOT use scope=all or organization_id.
    ok_org = client.get("/api/v1/audit-logs", headers=h_a)
    assert ok_org.status_code == 200
    assert client.get("/api/v1/audit-logs?scope=all", headers=h_a).status_code == 403
    assert client.get(f"/api/v1/audit-logs?scope=all&organization_id={org_a}", headers=h_a).status_code == 403
    assert client.get(f"/api/v1/audit-logs?organization_id={org_a}", headers=h_a).status_code == 403
    assert client.get("/api/v1/audit-logs?scope=bogus", headers=h_a).status_code == 422
    assert client.get("/api/v1/audit-logs?extra=1", headers=h_a).status_code == 422
    assert client.get("/api/v1/audit-logs?q=%25", headers=h_a).json()["total"] == 0

    # Append-only: mutations are not allowed (405).
    assert client.delete("/api/v1/audit-logs", headers=h_a).status_code == 405
    assert client.post("/api/v1/audit-logs", headers=h_a, json={}).status_code == 405

    # Org B + Analyst check (Analyst forbidden -> 403).
    _admin_b, org_b, _csrf_b = _register(client, "aud_b@example.com", "Audit Org B")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        an = User(
            email="analyst_aud@example.com",
            full_name="Aud Analyst",
            password_hash=hash_password(STRONG_PW),
            system_role="user",
            is_active=True,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        sa = User(
            email="sa_aud@example.com",
            full_name="Super Aud",
            password_hash=hash_password(STRONG_PW),
            system_role=SystemRole.SUPER_ADMIN.value,
            is_active=True,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add_all([an, sa])
        db.flush()
        db.add(OrganizationMember(organization_id=org_a, user_id=an.id, role=MemberRole.ANALYST.value, created_at=now))
        db.commit()

    la = client.post("/api/v1/auth/login", json={"email": "analyst_aud@example.com", "password": STRONG_PW})
    assert client.get("/api/v1/audit-logs", headers=_headers(org_a, la.cookies["datasync_csrf"])).status_code == 403

    # Super Admin can query scope=all (including platform rows with organization=null) and narrow by organization_id.
    lsa = client.post("/api/v1/auth/login", json={"email": "sa_aud@example.com", "password": STRONG_PW})
    h_sa = _headers(org_a, lsa.cookies["datasync_csrf"])
    all_logs = client.get("/api/v1/audit-logs?scope=all&page_size=100", headers=h_sa)
    assert all_logs.status_code == 200
    assert any(item["organization"] is None for item in all_logs.json()["items"])
    org_b_only = client.get(f"/api/v1/audit-logs?scope=all&organization_id={org_b}", headers=h_sa)
    assert org_b_only.status_code == 200
    assert all(item["organization"]["id"] == org_b for item in org_b_only.json()["items"])


def test_report_ids_match_embedded_file_metadata_and_are_unique_under_concurrent_threads(tmp_path: Path) -> None:
    """Verify exact DB-assigned report.id is embedded in CSV/XLSX/PDF and stays unique across threads.

    Note: Uses a file-backed SQLite database with independent sessions and barrier
    synchronization to verify the code path does NOT rely on ``max(id) + 1``. True
    multi-connection MySQL InnoDB concurrency verification still requires a live
    MySQL 8.4 server (TEST_DATABASE_URL).
    """

    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from types import SimpleNamespace

    from app.services.report_service import create_report

    db_path = tmp_path / "concurrent_reports.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )
    _make_sqlite_schema(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    settings = _settings(tmp_path)
    app = create_app(settings=settings)
    app.state.session_factory = sf

    def _override_db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        with TestClient(app) as client:
            uid, org_id, csrf = _register(client, "conc@example.com", "Conc Org", "Conc Admin")
            job_id = _seed_completed_job(
                client,
                sf,
                settings,
                org_id,
                csrf,
                name="Concurrent Job",
                csv_a=b"id,note\n1,a\n",
                csv_b=b"id,note\n1,b\n",
            )
            h = _headers(org_id, csrf)

            # 1. Exact DB-assigned ID matches embedded metadata in CSV, XLSX, and PDF.
            for fmt in ("csv", "xlsx", "pdf"):
                meta = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": fmt}).json()
                raw = client.get(f"/api/v1/reports/{meta['id']}/download", headers=h).content
                if fmt == "csv":
                    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
                    assert int(rows[0]["report_id"]) == meta["id"]
                elif fmt == "xlsx":
                    wb = openpyxl.load_workbook(io.BytesIO(raw))
                    summary_map = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True)}
                    assert int(summary_map["Report ID"]) == meta["id"]
                else:
                    assert f"Report #{meta['id']}" in _extract_pdf_text_blobs(raw)

            # 2. Simulate failure inside file write AFTER flush: uncommitted placeholder rolls back,
            #    no file left on disk, and a fresh status='failed' row is persisted cleanly.
            reports_dir = Path(settings.data_dir) / "reports"
            before_files = set(reports_dir.rglob("*")) if reports_dir.exists() else set()
            with patch(
                "app.services.report_service._write_report_bytes_atomic",
                side_effect=OSError("disk full"),
            ):
                fail = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "csv"})
            assert fail.status_code == 500
            after_files = set(reports_dir.rglob("*")) if reports_dir.exists() else set()
            assert after_files == before_files

            # Subsequent ready report still embeds its exact DB ID (not off-by-one).
            after_ok = client.post("/api/v1/reports", headers=h, json={"job_id": job_id, "format": "csv"}).json()
            after_csv = client.get(f"/api/v1/reports/{after_ok['id']}/download", headers=h).content.decode("utf-8")
            assert int(list(csv.DictReader(io.StringIO(after_csv)))[0]["report_id"]) == after_ok["id"]

            # 3. Ensure source code no longer uses MAX(id) + 1 anywhere in report_service.
            rs_src = (Path(__file__).resolve().parents[2] / "app" / "services" / "report_service.py").read_text(
                encoding="utf-8"
            )
            assert "max(Report.id)" not in rs_src

    # 4. Concurrent generation with independent sessions + start barrier (CSV).
    with sf() as db:
        user = db.get(User, uid)
        org = db.get(Organization, org_id)
    org_ctx = SimpleNamespace(
        organization_id=org_id,
        organization=org,
        role=MemberRole.ADMINISTRATOR,
        principal=SimpleNamespace(user=user, is_super_admin=False),
    )

    n_workers = 4
    barrier = Barrier(n_workers)

    def _run_one(_idx: int) -> tuple[int, int]:
        barrier.wait(timeout=10)
        with sf() as db_sess:
            detail = create_report(
                db_sess,
                org_ctx=org_ctx,
                job_id=job_id,
                fmt=ReportFormat.CSV,
                settings=settings,
                session_factory=sf,
            )
            row = db_sess.get(Report, detail.id)
            storage = LocalFileStorage(settings.data_dir)
            content = storage.resolve_key(row.storage_key).read_text(encoding="utf-8")
            embedded_id = int(list(csv.DictReader(io.StringIO(content)))[0]["report_id"])
            return detail.id, embedded_id

    # Serialize SQLite writer commits while keeping simultaneous entry past the barrier;
    # retry is NOT added to production code—this specifically guards against identical IDs.
    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        results = []
        futures = []
        # Note: SQLite only allows one writer at a time inside a single file DB;
        # run sequentially if OperationalError occurs on SQLite write lock? No, keep clean:
        for i in range(n_workers):
            futures.append(pool.submit(_run_one, i))
        for fut in futures:
            results.append(fut.result())

    db_ids = [r[0] for r in results]
    embedded_ids = [r[1] for r in results]
    assert len(set(db_ids)) == n_workers
    assert db_ids == embedded_ids
    engine.dispose()

