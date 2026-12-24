"""Worker maintenance tasks: prune expired revoked tokens and stale rate-limit windows."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from app.models.auth import RateLimitCounter, RevokedToken

logger = logging.getLogger(__name__)


def cleanup_expired_auth_rows(
    session_factory: sessionmaker[Session],
    *,
    now: datetime,
    rate_limit_retention_hours: int = 24,
) -> dict[str, int]:
    """Delete expired ``revoked_tokens`` and ``rate_limit_counters`` older than retention."""

    cutoff = now - timedelta(hours=max(1, rate_limit_retention_hours))
    with session_factory() as db:
        revoked_res = db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
        rl_res = db.execute(delete(RateLimitCounter).where(RateLimitCounter.window_start < cutoff))
        db.commit()
        counts = {
            "revoked_tokens_deleted": int(revoked_res.rowcount or 0),
            "rate_limits_deleted": int(rl_res.rowcount or 0),
        }
    if counts["revoked_tokens_deleted"] or counts["rate_limits_deleted"]:
        logger.info("Worker maintenance pruned expired auth rows", extra=counts)
    return counts
