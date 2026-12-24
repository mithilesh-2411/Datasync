"""FastAPI foundation tests: probes, error envelopes, request IDs, CORS, OpenAPI."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from app import __version__
from app.core.config import Settings
from app.core.deps import get_db
from app.core.errors import ConflictError, ErrorCode
from app.core.middleware import validate_request_origin
from app.main import create_app

SECRET = "k9!mP2$vL8@qR5#xZ1&wN4*bT7^yC3(hF6)dJ0"
DB_URL = "mysql+pymysql://datasync:pw@127.0.0.1:3306/datasync?charset=utf8mb4"


class _ValidationPayload(BaseModel):
    count: int


def _build_settings(**overrides) -> Settings:
    data = {
        "_env_file": None,
        "app_env": "test",
        "secret_key": SECRET,
        "database_url": DB_URL,
        "docs_enabled": True,
        "cors_origins": ["http://localhost:8080"],
    }
    data.update(overrides)
    return Settings(**data)


def test_health_and_request_id_propagation() -> None:
    app = create_app(_build_settings(), configure_app_logging=False)
    client = TestClient(app)

    # Generated UUID when header is missing.
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "service": "datasync-enterprise",
        "version": __version__,
    }
    generated_id = res.headers["X-Request-ID"]
    assert str(uuid.UUID(generated_id)) == generated_id

    # Reused when valid UUID is supplied.
    incoming = "7f0c6c1e-7cc9-4d6d-9a8b-0e2f9f0d6a11"
    res2 = client.get("/health", headers={"X-Request-ID": incoming})
    assert res2.headers["X-Request-ID"] == incoming

    # Replaced when incoming header is malformed.
    res3 = client.get("/health", headers={"X-Request-ID": "not-a-uuid"})
    assert res3.headers["X-Request-ID"] != "not-a-uuid"
    uuid.UUID(res3.headers["X-Request-ID"])


def test_ready_success_and_failure_envelope() -> None:
    app = create_app(_build_settings(), configure_app_logging=False)

    def ok_db():
        session = MagicMock()
        session.execute.return_value.scalar_one.return_value = 1
        yield session

    app.dependency_overrides[get_db] = ok_db
    client = TestClient(app)
    res_ok = client.get("/ready")
    assert res_ok.status_code == 200
    assert res_ok.json() == {"status": "ready", "database": "ok"}

    def broken_db():
        session = MagicMock()
        session.execute.side_effect = OperationalError("SELECT 1", {}, Exception("down"))
        yield session

    app.dependency_overrides[get_db] = broken_db
    res_fail = client.get("/ready")
    assert res_fail.status_code == 503
    body = res_fail.json()["error"]
    assert body["code"] == ErrorCode.SERVICE_UNAVAILABLE
    assert body["details"] == []
    assert body["request_id"] == res_fail.headers["X-Request-ID"]
    assert "OperationalError" not in body["message"]


def test_error_envelopes_for_app_error_validation_404_405_and_500() -> None:
    app = create_app(_build_settings(app_env="production", docs_enabled=False), configure_app_logging=False)

    @app.post("/_test/validate")
    def _validate(payload: _ValidationPayload):
        return payload

    @app.get("/_test/conflict")
    def _conflict():
        raise ConflictError("Already exists.", code=ErrorCode.MAPPING_NAME_EXISTS)

    @app.get("/_test/boom")
    def _boom():
        raise RuntimeError("SELECT * FROM secrets WHERE key='/etc/shadow'")

    client = TestClient(app, raise_server_exceptions=False)

    # AppError
    r_conflict = client.get("/_test/conflict")
    assert r_conflict.status_code == 409
    assert r_conflict.json()["error"]["code"] == ErrorCode.MAPPING_NAME_EXISTS
    assert r_conflict.json()["error"]["request_id"] == r_conflict.headers["X-Request-ID"]

    # Validation 422
    r_val = client.post("/_test/validate", json={"count": "not-an-int"})
    assert r_val.status_code == 422
    err = r_val.json()["error"]
    assert err["code"] == ErrorCode.VALIDATION_ERROR
    assert err["details"] and err["details"][0]["field"] == "count"

    # 404 & 405
    r_404 = client.get("/does-not-exist")
    assert r_404.status_code == 404
    assert r_404.json()["error"]["code"] == ErrorCode.NOT_FOUND

    r_405 = client.delete("/health")
    assert r_405.status_code == 405
    assert r_405.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR

    # 500 never exposes stack trace, SQL, or paths
    r_500 = client.get("/_test/boom")
    assert r_500.status_code == 500
    msg = r_500.json()["error"]["message"]
    assert r_500.json()["error"]["code"] == ErrorCode.INTERNAL_ERROR
    assert "SELECT" not in msg
    assert "/etc/shadow" not in msg
    assert "RuntimeError" not in msg


def test_docs_toggle_and_openapi_security_scheme() -> None:
    prod_app = create_app(_build_settings(app_env="production", docs_enabled=False), configure_app_logging=False)
    prod_client = TestClient(prod_app)
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404

    dev_app = create_app(_build_settings(docs_enabled=True), configure_app_logging=False)
    dev_client = TestClient(dev_app)
    assert dev_client.get("/docs").status_code == 200
    openapi = dev_client.get("/openapi.json").json()
    assert "BearerAuth" in openapi["components"]["securitySchemes"]


def test_origin_check_helper() -> None:
    from starlette.requests import Request

    def make_req(origin: str | None) -> Request:
        headers = [(b"origin", origin.encode("latin-1"))] if origin is not None else []
        scope = {"type": "http", "method": "POST", "path": "/api/v1/auth/login", "headers": headers}
        return Request(scope)

    validate_request_origin(make_req(None), ["http://localhost:8080"])
    validate_request_origin(make_req("http://localhost:8080"), ["http://localhost:8080"])

    import pytest
    from app.core.errors import ForbiddenError

    with pytest.raises(ForbiddenError) as exc_info:
        validate_request_origin(make_req("https://evil.example"), ["http://localhost:8080"])
    assert exc_info.value.code == ErrorCode.ORIGIN_NOT_ALLOWED
