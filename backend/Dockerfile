# DataSync Enterprise — Shared Backend Image (API, Migrate, Worker)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app

# Create a dedicated non-root runtime user and writable storage root.
RUN groupadd --gid 10001 datasync \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin datasync \
    && mkdir -p /data/uploads /data/reports /data/tmp \
    && chown -R datasync:datasync /data /app

# Install pinned production dependencies before copying source for layer caching.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend application and Alembic migrations.
COPY --chown=datasync:datasync alembic.ini ./
COPY --chown=datasync:datasync alembic ./alembic
COPY --chown=datasync:datasync app ./app

USER datasync

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --workers ${UVICORN_WORKERS:-2} --proxy-headers --forwarded-allow-ips ${FORWARDED_ALLOW_IPS:-127.0.0.1}"]
