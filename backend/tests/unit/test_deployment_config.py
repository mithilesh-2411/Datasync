"""Static validation tests for Phase 11 Docker, Compose, Nginx, and env deployment artifacts."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_required_deployment_files_exist() -> None:
    required = [
        REPO_ROOT / "backend" / "Dockerfile",
        REPO_ROOT / "backend" / ".dockerignore",
        REPO_ROOT / "frontend" / "Dockerfile",
        REPO_ROOT / "frontend" / ".dockerignore",
        REPO_ROOT / ".dockerignore",
        REPO_ROOT / "docker-compose.yml",
        REPO_ROOT / ".env.example",
        REPO_ROOT / "deploy" / "nginx" / "nginx.conf",
        REPO_ROOT / "deploy" / "nginx" / "default.conf",
        REPO_ROOT / "docs" / "deployment.md",
    ]
    missing = [str(p.relative_to(REPO_ROOT)) for p in required if not p.is_file() or p.stat().st_size == 0]
    assert missing == [], f"Missing or empty deployment files: {missing}"


def test_backend_dockerfile_hardening_and_entrypoints() -> None:
    df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in df
    assert "USER datasync" in df
    assert "requirements.txt" in df
    assert "alembic" in df
    assert "app.main:create_app" in df
    assert "HEALTHCHECK" in df
    assert "--proxy-headers" in df


def test_docker_compose_architecture_security_and_volumes() -> None:
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    # Required services and images
    for svc in ("db:", "migrate:", "api:", "worker:", "web:"):
        assert svc in compose
    assert "image: mysql:8.4" in compose
    assert "--default-time-zone=+00:00" in compose
    assert 'command: ["alembic", "upgrade", "head"]' in compose
    assert 'command: ["python", "-m", "app.worker"]' in compose
    assert "service_completed_successfully" in compose
    assert "service_healthy" in compose
    assert "stop_grace_period: 30s" in compose

    # Persistent volumes shared properly
    assert "mysql_data:/var/lib/mysql" in compose
    assert compose.count("datasync_files:/data") >= 2

    # Required secrets must fail fast when unset
    assert "${SECRET_KEY:?" in compose
    assert "${MYSQL_PASSWORD:?" in compose
    assert "${MYSQL_ROOT_PASSWORD:?" in compose

    # Only web publishes a host port (no exposed 3306 or 8000 on host)
    assert '"3306:' not in compose
    assert "3306:3306" not in compose
    assert "8000:8000" not in compose
    assert '${WEB_PORT:-8080}:80' in compose


def test_nginx_config_security_headers_proxy_and_limits() -> None:
    main_conf = (REPO_ROOT / "deploy" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    site_conf = (REPO_ROOT / "deploy" / "nginx" / "default.conf").read_text(encoding="utf-8")

    assert "server_tokens off;" in main_conf
    assert "include /etc/nginx/conf.d/*.conf;" in main_conf

    assert "upstream datasync_api" in site_conf
    assert "server api:8000;" in site_conf
    assert "client_max_body_size 30m;" in site_conf
    assert "proxy_read_timeout 120s;" in site_conf
    assert "X-Forwarded-For" in site_conf
    assert "X-Forwarded-Proto" in site_conf
    assert "X-Content-Type-Options" in site_conf
    assert "X-Frame-Options" in site_conf
    assert "Content-Security-Policy" in site_conf
    assert "location ~ /\\." in site_conf
    assert "location /api/" in site_conf
    assert "location = /health" in site_conf
    assert "location = /ready" in site_conf


def test_env_example_contains_no_real_secrets_and_covers_settings() -> None:
    env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for key in (
        "APP_ENV=",
        "SECRET_KEY=",
        "DATABASE_URL=",
        "DATA_DIR=",
        "MAX_UPLOAD_SIZE_MB=",
        "REPORT_PDF_MAX_DETAIL_ROWS=",
        "COOKIE_SECURE=",
        "CORS_ORIGINS=",
        "DOCS_ENABLED=",
        "SMTP_ENABLED=",
        "MYSQL_DATABASE=",
        "MYSQL_USER=",
        "MYSQL_PASSWORD=",
        "MYSQL_ROOT_PASSWORD=",
        "WEB_PORT=",
        "UVICORN_WORKERS=",
    ):
        assert key in env_text, f"Missing {key} in .env.example"

    # Must only contain placeholder secret/password values
    assert re.search(r"SECRET_KEY=replace-with", env_text)
    assert re.search(r"MYSQL_PASSWORD=replace-with", env_text)
    assert re.search(r"MYSQL_ROOT_PASSWORD=replace-with", env_text)
