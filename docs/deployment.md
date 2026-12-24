# DataSync Enterprise — Docker Deployment Guide

This guide describes how to deploy the full DataSync Enterprise stack using Docker and Docker Compose.

## Architecture

| Service | Image / Build | Purpose | Exposed Ports | Persistent Volumes |
|---|---|---|---|---|
| `db` | `mysql:8.4` | MySQL 8.4 LTS database (UTC, `utf8mb4_0900_ai_ci`) | Internal only | `mysql_data:/var/lib/mysql` |
| `migrate` | `./backend/Dockerfile` | One-shot `alembic upgrade head` | None | None |
| `api` | `./backend/Dockerfile` | FastAPI + Uvicorn (non-root user `datasync`) | Internal `8000` | `datasync_files:/data` |
| `worker` | `./backend/Dockerfile` | Independent reconciliation worker (`python -m app.worker`) | None | `datasync_files:/data` |
| `web` | `./frontend/Dockerfile` | Nginx reverse proxy & static asset server | `${WEB_PORT:-8080}:80` | None |

Only `web` publishes a host port. `db`, `api`, and `worker` communicate strictly on the private `datasync_net` bridge network.

## 1. Prerequisites

- Docker Engine 24+ (with BuildKit)
- Docker Compose v2 (`docker compose version`)
- At least 2 vCPU and 2 GB RAM recommended (more for large 100k-row reconciliations)
- For public production deployments: a TLS-terminating reverse proxy/load balancer forwarding HTTPS to `web`

## 2. Environment Configuration

Copy the template and generate strong random secrets:

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `.env` and set **at minimum**:

- `SECRET_KEY` (required, ≥ 32 bytes, high entropy; production rejects weak/placeholder values)
- `MYSQL_PASSWORD` (required)
- `MYSQL_ROOT_PASSWORD` (required)
- `APP_ENV=production`
- `COOKIE_SECURE=true` (when served over HTTPS; set `false` only for local plain-HTTP evaluation on `http://localhost:8080`)
- `DOCS_ENABLED=false` (recommended in production)
- `CORS_ORIGINS=["https://your-domain.example"]` and `APP_PUBLIC_URL=https://your-domain.example`

Never commit `.env` to version control.

## 3. Initial Deployment

Build images and start the complete stack:

```bash
docker compose build
docker compose up -d
```

Startup order is enforced automatically:
1. `db` starts and passes its `mysqladmin ping` health check.
2. `migrate` runs `alembic upgrade head` once and exits `0`.
3. `api` and `worker` start only after `db` is healthy and `migrate` succeeds.
4. `web` starts only after `api` passes `/ready`.

## 4. Bootstrap Initial Super Admin

Create the first global Super Admin account via the CLI inside the `api` container:

```bash
docker compose exec api python -m app.cli bootstrap-super-admin \
  --email admin@example.com \
  --full-name "Platform Administrator"
```

## 5. Checking Service Health & Logs

```bash
docker compose ps
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8080/ready

# Follow logs for specific services
docker compose logs -f api
docker compose logs -f worker
docker compose logs -f migrate
docker compose logs -f web
```

## 6. Stopping, Restarting, and Upgrading

```bash
# Graceful stop (worker receives SIGTERM with a 30s grace period)
docker compose down

# Restart API/worker while preserving volumes and DB state
docker compose restart api worker

# Upgrade to a new release (migrations run automatically via `migrate`)
docker compose build
docker compose up -d
```

**Never** pass `-v` to `docker compose down` in production unless you intend to permanently erase `mysql_data` and `datasync_files`.

## 7. Persistent Storage Locations

- `mysql_data`: MySQL 8.4 data files (`/var/lib/mysql`).
- `datasync_files`: Uploaded datasets (`/data/uploads`), generated reports (`/data/reports`), and temporary upload/report files (`/data/tmp`), shared between `api` and `worker`.

Inspect volume metadata:

```bash
docker volume ls | grep datasync
docker volume inspect datasync-enterprise_datasync_files
```

## 8. Database Backup and Restore

**Backup MySQL:**

```bash
docker compose exec -T db sh -c \
  'mysqldump -u root -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers "$MYSQL_DATABASE"' \
  > backup-$(date -u +%Y%m%dT%H%M%SZ).sql
```

**Restore MySQL:**

```bash
docker compose exec -T db sh -c \
  'mysql -u root -p"$MYSQL_ROOT_PASSWORD" "$MYSQL_DATABASE"' \
  < backup-YYYYMMDDTHHMMSSZ.sql
```

Back up `datasync_files` alongside MySQL so uploaded dataset evidence and generated reports stay consistent with DB rows.

## 9. Troubleshooting

- **`migrate` exits non-zero:** Inspect `docker compose logs migrate`. Verify `MYSQL_PASSWORD` matches the initialized volume and that `db` is healthy.
- **`api` refuses to start in production:** Verify `SECRET_KEY` is at least 32 bytes, contains no placeholder fragments, and has high character diversity.
- **Browser login fails on local HTTP:** Set `COOKIE_SECURE=false` in `.env` when testing on `http://localhost:8080`, then recreate `api`. Restore `COOKIE_SECURE=true` behind HTTPS.
- **Large upload returns HTTP 413:** Confirm `client_max_body_size` in `deploy/nginx/default.conf` exceeds `MAX_UPLOAD_SIZE_MB` plus multipart overhead (default `30m` for `25` MB uploads).
- **Worker not picking up jobs:** Check `docker compose logs worker`, confirm `datasync_files` is mounted on both `api` and `worker`, and verify queued jobs have `next_attempt_at <= UTC_TIMESTAMP()`.

## 10. Production Security Checklist

- Serve `web` strictly behind HTTPS/TLS termination (`COOKIE_SECURE=true`, HSTS enabled at the TLS terminator).
- Keep `DOCS_ENABLED=false` in production.
- Do not expose port `3306` or `8000` on the host network.
- Restrict `CORS_ORIGINS` to exact production origins (wildcards are rejected).
- Restrict `FORWARDED_ALLOW_IPS` to the exact Nginx reverse-proxy IP (`WEB_PROXY_IP=172.28.0.10` on `DOCKER_SUBNET=172.28.0.0/24`). Never use `"*"` in production.
- Keep `TRUSTED_PROXY_HOPS` aligned with the number of trusted proxies in front of FastAPI (`1` for the bundled Nginx `web` service; increase if adding an external TLS terminator in front of `web`).
- Run `api` and `worker` as the non-root `datasync` user (UID/GID `10001`).
- Keep `SMTP_ENABLED=false` unless valid TLS-enabled SMTP credentials are configured.
- Rotate `SECRET_KEY` carefully (rotation invalidates active sessions and CSRF tokens).
- Security headers (including strict CSP `script-src 'self'; style-src 'self'`) are managed centrally in `deploy/nginx/security-headers.conf` and included in every Nginx location block that defines `add_header`.
