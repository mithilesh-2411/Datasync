"""Structured JSON logging and secret redaction tests."""

from __future__ import annotations

import json
import logging

from app.core.logging import (
    REDACTED,
    JsonLogFormatter,
    actor_user_id_var,
    organization_id_var,
    request_id_var,
)


def test_json_formatter_includes_context_and_redacts_secrets() -> None:
    formatter = JsonLogFormatter()
    req_tok = request_id_var.set("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    actor_tok = actor_user_id_var.set(7)
    org_tok = organization_id_var.set(3)
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="Header Bearer supersecret.jwt.token token=rawtok password=MyPassword!1",
            args=(),
            exc_info=None,
        )
        record.password = "plain-secret"
        record.nested = {
            "authorization": "Bearer abcdef",
            "smtp_password": "smtp-value",
            "csrf_token": "nonce.sig",
            "safe_field": "visible",
        }
        rendered = json.loads(formatter.format(record))
    finally:
        request_id_var.reset(req_tok)
        actor_user_id_var.reset(actor_tok)
        organization_id_var.reset(org_tok)

    assert rendered["request_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert rendered["actor_user_id"] == 7
    assert rendered["organization_id"] == 3
    assert "MyPassword!1" not in rendered["message"]
    assert "rawtok" not in rendered["message"]
    assert "supersecret.jwt.token" not in rendered["message"]
    assert rendered["password"] == REDACTED
    assert rendered["nested"]["authorization"] == REDACTED
    assert rendered["nested"]["smtp_password"] == REDACTED
    assert rendered["nested"]["csrf_token"] == REDACTED
    assert rendered["nested"]["safe_field"] == "visible"
