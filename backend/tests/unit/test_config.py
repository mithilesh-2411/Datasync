"""Settings validation tests covering bounds, CORS, SMTP, and production secrets."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG_SECRET = "k9!mP2$vL8@qR5#xZ1&wN4*bT7^yC3(hF6)dJ0"
DB_URL = "mysql+pymysql://datasync:pw@127.0.0.1:3306/datasync?charset=utf8mb4"


def _make_settings(**overrides):
    base = {
        "_env_file": None,
        "app_env": "development",
        "secret_key": STRONG_SECRET,
        "database_url": DB_URL,
    }
    base.update(overrides)
    return Settings(**base)


def test_defaults_by_environment() -> None:
    dev = _make_settings(app_env="development")
    assert dev.cookie_secure is False
    assert dev.docs_enabled is True
    assert dev.access_token_expire_minutes == 30
    assert dev.worker_max_retries == 3
    assert dev.worker_retry_backoff_base_seconds == 60
    assert dev.smtp_enabled is False
    assert dev.max_upload_size_bytes == 25 * 1024 * 1024
    assert dev.xlsx_max_uncompressed_bytes == 200 * 1024 * 1024

    prod = _make_settings(app_env="production")
    assert prod.cookie_secure is True
    assert prod.docs_enabled is False


def test_production_refuses_short_placeholder_and_low_entropy_secrets() -> None:
    with pytest.raises(ValidationError):
        _make_settings(app_env="production", secret_key="too-short")
    with pytest.raises(ValidationError):
        _make_settings(
            app_env="production",
            secret_key="replace-with-a-random-string-at-least-32-bytes-long",
        )
    with pytest.raises(ValidationError):
        _make_settings(
            app_env="production",
            secret_key="a" * 40,
        )
    with pytest.raises(ValidationError):
        _make_settings(
            app_env="production",
            secret_key="datasync-dev-secret-value-1234567890",
        )
    with pytest.raises(ValidationError):
        _make_settings(app_env="development", secret_key="   ")


def test_numeric_bounds_and_d6_retry_ceiling() -> None:
    for bad in (
        {"access_token_expire_minutes": 4},
        {"access_token_expire_minutes": 121},
        {"max_upload_size_mb": 0},
        {"max_upload_size_mb": 201},
        {"worker_max_retries": -1},
        {"worker_max_retries": 4},  # D6 hard ceiling is 3
        {"worker_retry_backoff_base_seconds": 0},
        {"worker_retry_backoff_base_seconds": 3601},
        {"worker_poll_interval_seconds": 0},
        {"worker_stale_after_seconds": 30},
        {"rate_limit_login_email_per_minute": 0},
        {"rate_limit_login_ip_per_minute": 0},
        {"rate_limit_register_per_hour": 0},
        {"rate_limit_password_change_per_15_min": 0},
        {"rate_limit_upload_per_hour": 0},
        {"rate_limit_reconciliation_per_hour": 0},
        {"rate_limit_report_per_hour": 0},
        {"report_pdf_max_detail_rows": 0},
        {"max_upload_size_mb": 50, "xlsx_max_uncompressed_mb": 40},
        {"log_level": "VERBOSE"},
    ):
        with pytest.raises(ValidationError):
            _make_settings(**bad)

    assert _make_settings(worker_max_retries=0).worker_max_retries == 0
    assert _make_settings(worker_max_retries=3).worker_max_retries == 3


def test_cors_origins_parsing_and_wildcard_rejection() -> None:
    s_json = _make_settings(cors_origins='["http://localhost:8080/", "https://app.example.com"]')
    assert s_json.cors_origins == ["http://localhost:8080", "https://app.example.com"]

    s_csv = _make_settings(cors_origins="http://localhost:8080, https://app.example.com/")
    assert s_csv.cors_origins == ["http://localhost:8080", "https://app.example.com"]

    with pytest.raises(ValidationError):
        _make_settings(cors_origins='["*"]')
    with pytest.raises(ValidationError):
        _make_settings(cors_origins="ftp://invalid.example.com")


def test_smtp_validation_when_enabled() -> None:
    with pytest.raises(ValidationError):
        _make_settings(smtp_enabled=True, smtp_host="", smtp_from_email="noreply@example.com")
    with pytest.raises(ValidationError):
        _make_settings(smtp_enabled=True, smtp_host="smtp.example.com", smtp_from_email="invalid")

    cfg = _make_settings(
        smtp_enabled=True,
        smtp_host="smtp.example.com",
        smtp_from_email="noreply@example.com",
    )
    assert cfg.smtp_enabled is True
    assert cfg.smtp_port == 587
