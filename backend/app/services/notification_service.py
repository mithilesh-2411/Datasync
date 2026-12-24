"""Optional email notification service (D8: disabled by default, logged as skipped)."""

from __future__ import annotations

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.core.enums import NotificationChannel, NotificationStatus
from app.models.notifications import NotificationLog

logger = logging.getLogger(__name__)


def _safe_error_message(exc: Exception) -> str:
    """Return a bounded, credential-free error description."""

    return f"Email delivery failed ({type(exc).__name__})."[:1000]


def _build_link(settings: Settings, hash_path: str) -> str:
    base = settings.app_public_url.rstrip("/")
    return f"{base}/index.html{hash_path}"


def _send_smtp_email(
    settings: Settings,
    *,
    recipient_email: str,
    subject: str,
    body_text: str,
) -> str:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg_id = make_msgid(domain="datasync.local")
    msg["Message-ID"] = msg_id
    msg.set_content(body_text)

    with smtplib.SMTP(
        host=settings.smtp_host,
        port=settings.smtp_port,
        timeout=settings.smtp_timeout_seconds,
    ) as client:
        if settings.smtp_starttls:
            client.starttls()
        if settings.smtp_username and settings.smtp_password:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(msg)
    return msg_id


def dispatch_email_notification(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    organization_id: int | None,
    user_id: int | None,
    event_type: str,
    recipient_email: str,
    subject: str,
    template: str,
    body_text: str,
    payload: dict[str, Any] | None = None,
    clock: Clock = utcnow,
) -> str:
    """Persist a ``notification_logs`` entry and send via SMTP only when enabled.

    Never raises into callers: notification delivery must not alter business outcomes.
    """

    now: datetime = clock()
    status = NotificationStatus.SKIPPED.value
    provider_message_id: str | None = None
    error_message: str | None = None
    sent_at: datetime | None = None

    if settings.smtp_enabled:
        try:
            provider_message_id = _send_smtp_email(
                settings,
                recipient_email=recipient_email,
                subject=subject,
                body_text=body_text,
            )
            status = NotificationStatus.SENT.value
            sent_at = now
        except Exception as exc:
            status = NotificationStatus.FAILED.value
            error_message = _safe_error_message(exc)
            logger.warning(
                "Notification delivery failed",
                extra={"event_type": event_type, "error_type": type(exc).__name__},
            )
    else:
        logger.info(
            "Notification skipped because SMTP is disabled",
            extra={"event_type": event_type},
        )

    try:
        with session_factory() as db:
            db.add(
                NotificationLog(
                    organization_id=organization_id,
                    user_id=user_id,
                    channel=NotificationChannel.EMAIL.value,
                    event_type=event_type[:50],
                    recipient_email=recipient_email[:255],
                    subject=subject[:255],
                    template=template[:80],
                    payload=payload,
                    status=status,
                    provider_message_id=provider_message_id,
                    error_message=error_message,
                    sent_at=sent_at,
                    created_at=now,
                )
            )
            db.commit()
    except Exception as exc:
        logger.error(
            "Failed to record notification log",
            extra={"event_type": event_type, "error_type": type(exc).__name__},
        )
    return status


def notify_exception_assigned(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    organization_id: int,
    assignee_id: int,
    assignee_email: str,
    assignee_name: str,
    exception_id: int,
    exception_title: str,
    clock: Clock = utcnow,
) -> str:
    """Send or skip ``exception_assigned`` notification after commit."""

    link = _build_link(settings, f"#/exceptions/{exception_id}")
    subject = f"[DataSync] Exception #{exception_id} assigned to you"
    body = (
        f"Hello {assignee_name},\n\n"
        f"Exception #{exception_id} ({exception_title}) has been assigned to you.\n"
        f"Review it here: {link}\n"
    )
    return dispatch_email_notification(
        session_factory,
        settings=settings,
        organization_id=organization_id,
        user_id=assignee_id,
        event_type="exception_assigned",
        recipient_email=assignee_email,
        subject=subject,
        template="exception_assigned",
        body_text=body,
        payload={"exception_id": exception_id, "link": link},
        clock=clock,
    )


def notify_reconciliation_outcome(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    organization_id: int,
    recipient_user_id: int,
    recipient_email: str,
    recipient_name: str,
    job_id: int,
    job_name: str,
    succeeded: bool,
    summary_text: str,
    clock: Clock = utcnow,
) -> str:
    """Send or skip ``reconciliation_completed`` / ``reconciliation_failed`` notification."""

    event_type = "reconciliation_completed" if succeeded else "reconciliation_failed"
    status_label = "completed" if succeeded else "failed"
    link = _build_link(settings, f"#/reconciliation/{job_id}")
    subject = f"[DataSync] Reconciliation job #{job_id} {status_label}"
    body = (
        f"Hello {recipient_name},\n\n"
        f"Reconciliation job '{job_name}' (#{job_id}) {status_label}.\n"
        f"{summary_text}\n"
        f"View details: {link}\n"
    )
    return dispatch_email_notification(
        session_factory,
        settings=settings,
        organization_id=organization_id,
        user_id=recipient_user_id,
        event_type=event_type,
        recipient_email=recipient_email,
        subject=subject,
        template=event_type,
        body_text=body,
        payload={"job_id": job_id, "status": status_label, "link": link},
        clock=clock,
    )
