import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Awaitable, Callable, Optional

from app.config import settings

logger = logging.getLogger(__name__)

# Optional test hook: async def(to_email, subject, body, metadata) -> None
_test_email_sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]] = None


def set_test_email_sink(sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]]) -> None:
    """Register an async sink for automated tests so emails are captured without SMTP."""
    global _test_email_sink
    _test_email_sink = sink


def _send_smtp_sync(to_email: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(msg)


async def send_transactional_email(
    to_email: str,
    subject: str,
    body: str,
    metadata: Optional[dict] = None,
) -> bool:
    """
    Deliver transactional email via configured SMTP provider.
    Never logs raw verification/recovery tokens.
    """
    if _test_email_sink is not None:
        await _test_email_sink(to_email, subject, body, metadata or {})
        return True

    if not settings.SMTP_HOST:
        if settings.is_production:
            logger.error("SMTP_HOST is not configured in production; email to %s was not sent.", to_email)
            return False
        logger.warning("SMTP_HOST not configured (non-production); skipping SMTP send for '%s'.", subject)
        return False

    try:
        await asyncio.to_thread(_send_smtp_sync, to_email, subject, body)
        logger.info("Transactional email '%s' dispatched successfully.", subject)
        return True
    except Exception as exc:
        logger.error("Failed to dispatch transactional email '%s': %s", subject, exc)
        return False


async def send_password_reset_email(to_email: str, raw_token: str) -> bool:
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
        metadata={"kind": "password_reset", "token": raw_token},
    )


async def send_verification_email(to_email: str, raw_token: str) -> bool:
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
        metadata={"kind": "email_verification", "token": raw_token},
    )
