import asyncio
import logging
import smtplib
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import EmailOutbox

logger = logging.getLogger(__name__)

_test_email_sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]] = None


def set_test_email_sink(sink: Optional[Callable[[str, str, str, dict], Awaitable[None]]]) -> None:
    """Register an async sink for automated tests so emails are captured without external calls."""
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


def _parse_sender(raw: str) -> tuple[Optional[str], str]:
    name, addr = parseaddr((raw or "").strip())
    return (name or None), (addr or (raw or "").strip())


def build_https_email_request(
    to_email: str,
    subject: str,
    body: str,
    *,
    api_url: Optional[str] = None,
    api_key: Optional[str] = None,
    from_email: Optional[str] = None,
    provider: Optional[str] = None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Build provider-specific headers and JSON payload for HTTPS email delivery."""
    url = (api_url or settings.EMAIL_API_URL or "").strip()
    key = api_key if api_key is not None else settings.EMAIL_API_KEY
    sender_raw = (from_email or settings.SMTP_FROM_EMAIL or "").strip()
    if not url or not key:
        raise RuntimeError("EMAIL_API_URL and EMAIL_API_KEY are required for https_api transport.")

    resolved = (provider or settings.EMAIL_API_PROVIDER or "auto").strip().lower()
    if resolved == "auto":
        host = (urlparse(url).hostname or "").lower()
        if "postmarkapp.com" in host:
            resolved = "postmark"
        elif "brevo.com" in host or "sendinblue.com" in host:
            resolved = "brevo"
        elif "sendgrid.com" in host:
            resolved = "sendgrid"
        else:
            resolved = "resend"

    sender_name, sender_addr = _parse_sender(sender_raw)
    sender_obj: dict[str, str] = {"email": sender_addr}
    if sender_name:
        sender_obj["name"] = sender_name

    if resolved == "postmark":
        headers = {
            "X-Postmark-Server-Token": key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "From": sender_raw,
            "To": to_email,
            "Subject": subject,
            "TextBody": body,
            "MessageStream": "outbound",
        }
    elif resolved == "brevo":
        headers = {
            "api-key": key,
            "accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {
            "sender": sender_obj,
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": body,
        }
    elif resolved == "sendgrid":
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": sender_obj,
            "subject": subject,
            "content": [{"type": "text/plain", "value": body}],
        }
    else:
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "from": sender_raw,
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
    return url, headers, payload


async def _send_https_api(to_email: str, subject: str, body: str) -> None:
    """
    Transactional HTTPS Email API adapter (CP4-05 / CP-15S) for platforms where outbound
    SMTP is restricted. Supports Resend, Postmark, Brevo, and SendGrid payloads.
    """
    url, headers, payload = build_https_email_request(to_email, subject, body)
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()


async def _deliver_via_configured_transport(to_email: str, subject: str, body: str, metadata: dict) -> tuple[bool, int, Optional[str]]:
    if _test_email_sink is not None:
        try:
            await _test_email_sink(to_email, subject, body, metadata)
            return True, 1, None
        except Exception as exc:
            return False, 1, str(exc)

    transport = (settings.EMAIL_TRANSPORT or "smtp").strip().lower()
    if transport == "https_api":
        if not settings.EMAIL_API_URL or not settings.EMAIL_API_KEY:
            return False, 0, "EMAIL_API_URL or EMAIL_API_KEY not configured."
    else:
        if not settings.SMTP_HOST:
            return False, 0, "SMTP_HOST is not configured."

    max_attempts = max(1, settings.EMAIL_MAX_RETRIES + 1)
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        try:
            if transport == "https_api":
                await _send_https_api(to_email, subject, body)
            else:
                await asyncio.to_thread(_send_smtp_sync, to_email, subject, body)
            return True, attempt, None
        except Exception as exc:
            last_err = str(exc)
            logger.warning("Email delivery attempt %d/%d (%s) failed: %s", attempt, max_attempts, transport, exc)
            if attempt < max_attempts:
                await asyncio.sleep(min(2 ** (attempt - 1), 4))
    return False, max_attempts, last_err


async def send_transactional_email(
    to_email: str,
    subject: str,
    body: str,
    email_kind: str = "transactional",
    metadata: Optional[dict] = None,
    db: Optional[AsyncSession] = None,
    *,
    retain_retry_body: bool = True,
) -> bool:
    """
    Deliver transactional email with recoverable EmailOutbox persistence (CP4-05).
    Ordinary messages can retain a retry body until delivered. Authentication
    links stay in memory and use the application's bounded immediate retries.
    """
    outbox_row: Optional[EmailOutbox] = None
    if db is not None:
        now = _utcnow()
        outbox_row = EmailOutbox(
            id=uuid.uuid4(),
            recipient_email=to_email,
            email_kind=email_kind,
            subject=subject[:255],
            body_text=body if retain_retry_body else None,
            status="pending",
            attempts=0,
            created_at=now,
            updated_at=now,
        )
        db.add(outbox_row)
        await db.commit()

    sent, attempts, err = await _deliver_via_configured_transport(to_email, subject, body, metadata or {})

    if db is not None and outbox_row is not None:
        outbox_row.status = "sent" if sent else "failed"
        outbox_row.attempts = (outbox_row.attempts or 0) + attempts
        outbox_row.last_error = err[:1000] if err else None
        if sent:
            outbox_row.body_text = None  # Scrub sensitive link/body once delivered
        outbox_row.updated_at = _utcnow()
        await db.commit()

    return sent


async def retry_failed_emails(db: AsyncSession, limit: int = 25) -> dict:
    """Recoverable outbox worker: retries pending/failed emails that still have body_text."""
    now = _utcnow()
    for kind, ttl in (
        ("password_reset", timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)),
        ("email_verification", timedelta(hours=settings.EMAIL_VERIFICATION_EXPIRE_HOURS)),
    ):
        await db.execute(
            update(EmailOutbox)
            .where(
                EmailOutbox.email_kind == kind,
                EmailOutbox.created_at <= now - ttl,
                EmailOutbox.body_text.is_not(None),
            )
            .values(body_text=None, status="expired", updated_at=now)
        )
    await db.commit()
    res = await db.execute(
        select(EmailOutbox)
        .where(EmailOutbox.status.in_(["pending", "failed"]), EmailOutbox.body_text.is_not(None))
        .order_by(EmailOutbox.updated_at.asc())
        .limit(limit)
    )
    rows = res.scalars().all()
    sent_count = 0
    failed_count = 0

    for row in rows:
        ok, attempts, err = await _deliver_via_configured_transport(
            row.recipient_email, row.subject, row.body_text or "", {"kind": row.email_kind, "retry": True}
        )
        row.attempts = (row.attempts or 0) + attempts
        row.updated_at = _utcnow()
        if ok:
            row.status = "sent"
            row.last_error = None
            row.body_text = None
            sent_count += 1
        else:
            row.status = "failed"
            row.last_error = err[:1000] if err else None
            failed_count += 1
        await db.commit()

    return {"processed": len(rows), "sent": sent_count, "failed": failed_count}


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
        retain_retry_body=False,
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
        retain_retry_body=False,
    )
