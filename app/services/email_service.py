import asyncio
import logging
import smtplib
import ssl
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Awaitable, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import EmailOutbox

logger = logging.getLogger(__name__)

_test_email_sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]] = None


def set_test_email_sink(sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]]) -> None:
    """Register an async sink for automated tests so emails are captured without SMTP."""
    global _test_email_sink
    _test_email_sink = sink


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _send_smtp_sync(to_email: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    tls_context = ssl.create_default_context()
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        server.ehlo()
        if settings.SMTP_USE_TLS:
            server.starttls(context=tls_context)
            server.ehlo()
        if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(msg)


async def send_transactional_email(
    to_email: str,
    subject: str,
    body: str,
    email_kind: str = "transactional",
    metadata: Optional[dict] = None,
    db: Optional[AsyncSession] = None,
) -> bool:
    """
    Deliver transactional email with strict TLS validation, bounded retries,
    and persistent EmailOutbox tracking. Never reports success when delivery fails
    and never logs raw tokens.
    """
    outbox_row: Optional[EmailOutbox] = None
    if db is not None:
        now = _utcnow()
        outbox_row = EmailOutbox(
            id=uuid.uuid4(),
            recipient_email=to_email,
            email_kind=email_kind,
            subject=subject[:255],
            status="pending",
            attempts=0,
            created_at=now,
            updated_at=now,
        )
        db.add(outbox_row)
        await db.commit()

    async def _record_outcome(sent: bool, attempts: int, err: Optional[str]) -> bool:
        if db is not None and outbox_row is not None:
            outbox_row.status = "sent" if sent else "failed"
            outbox_row.attempts = attempts
            outbox_row.last_error = err[:1000] if err else None
            outbox_row.updated_at = _utcnow()
            await db.commit()
        return sent

    if _test_email_sink is not None:
        try:
            await _test_email_sink(to_email, subject, body, metadata or {})
            return await _record_outcome(True, 1, None)
        except Exception as exc:
            logger.error("Test email sink failed for '%s': %s", email_kind, exc)
            return await _record_outcome(False, 1, str(exc))

    if not settings.SMTP_HOST:
        err = "SMTP_HOST is not configured."
        if settings.is_production:
            logger.error("Transactional email '%s' failed: %s", email_kind, err)
        else:
            logger.warning("Transactional email '%s' not sent (non-production): %s", email_kind, err)
        return await _record_outcome(False, 0, err)

    max_attempts = max(1, settings.EMAIL_MAX_RETRIES + 1)
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        try:
            await asyncio.to_thread(_send_smtp_sync, to_email, subject, body)
            logger.info("Transactional email '%s' delivered (attempt %d).", email_kind, attempt)
            return await _record_outcome(True, attempt, None)
        except Exception as exc:
            last_err = str(exc)
            logger.warning("SMTP delivery attempt %d/%d failed for '%s': %s", attempt, max_attempts, email_kind, exc)
            if attempt < max_attempts:
                await asyncio.sleep(min(2 ** (attempt - 1), 4))

    logger.error("Transactional email '%s' failed after %d attempts.", email_kind, max_attempts)
    return await _record_outcome(False, max_attempts, last_err)


async def send_password_reset_email(
    to_email: str,
    raw_token: str,
    db: Optional[AsyncSession] = None,
) -> bool:
    reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw_token}"
    subject = "Reset your MatchInfluence password"
    body = (
        "We received a request to reset your MatchInfluence password.\n\n"
        f"Use the link below within {settings.PASSWORD_RESET_EXPIRE_MINUTES} minutes:\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email."
    )
    return await send_transactional_email(
        to_email=to_email,
        subject=subject,
        body=body,
        email_kind="password_reset",
        metadata={"kind": "password_reset", "token": raw_token},
        db=db,
    )


async def send_verification_email(
    to_email: str,
    raw_token: str,
    db: Optional[AsyncSession] = None,
) -> bool:
    verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={raw_token}"
    subject = "Verify your MatchInfluence email address"
    body = (
        "Welcome to MatchInfluence.\n\n"
        f"Verify your email address within {settings.EMAIL_VERIFICATION_EXPIRE_HOURS} hours:\n"
        f"{verify_url}\n\n"
        "If you did not create an account, you can ignore this email."
    )
    return await send_transactional_email(
        to_email=to_email,
        subject=subject,
        body=body,
        email_kind="email_verification",
        metadata={"kind": "email_verification", "token": raw_token},
        db=db,
    )
