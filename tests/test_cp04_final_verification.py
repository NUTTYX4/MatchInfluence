import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, settings
from app.core.security import verify_recaptcha_token
from app.models.influencer import EmailOutbox
from app.models.user import OAuthIdentity, User, UserSession
from app.services.batch_ingestion import run_bounded_ingestion_batch
from app.services.email_service import retry_failed_emails, send_transactional_email, set_test_email_sink
from app.services.oidc_service import set_oidc_test_overrides


def _make_rsa():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


@pytest.mark.asyncio
async def test_cp4_01_absolute_family_expiry_and_idle_activity_update(
    client: AsyncClient, db_session: AsyncSession
):
    await client.post("/auth/register", json={"email": "fam@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "fam@example.com", "password": "StrongPassword123"})

    sess = (await db_session.execute(select(UserSession))).scalar_one()
    orig_family_exp = sess.family_expires_at

    # Move last_activity_at back 2 minutes -> authenticated /auth/me MUST advance last_activity_at
    sess.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    await db_session.commit()
    old_act = sess.last_activity_at

    me = await client.get("/auth/me")
    assert me.status_code == 200
    await db_session.refresh(sess)
    assert sess.last_activity_at > old_act

    # Refresh rotation MUST preserve original family_expires_at (never extend absolute family lifetime)
    csrf = client.cookies.get("csrf_token")
    r1 = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert r1.status_code == 200

    new_sess = (
        await db_session.execute(select(UserSession).where(UserSession.revoked_at.is_(None)))
    ).scalar_one()
    assert abs((new_sess.family_expires_at - orig_family_exp).total_seconds()) < 1.0

    # Once family_expires_at is in the past, refresh MUST fail with 401
    new_sess.family_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    await db_session.commit()
    csrf2 = client.cookies.get("csrf_token")
    r2 = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf2})
    assert r2.status_code == 401


@pytest.mark.asyncio
async def test_cp4_02_streamed_body_limit_and_untrusted_proxy_rate_limit(client: AsyncClient):
    # Untrusted X-Forwarded-For MUST NOT bypass rate limits
    settings.TRUST_ALL_PROXIES = False
    settings.TRUSTED_PROXY_IPS = "10.0.0.1"  # testclient peer is not in trusted proxies
    statuses = []
    for i in range(6):
        r = await client.post(
            "/auth/forgot-password",
            json={"email": f"u{i}@example.com"},
            headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},
        )
        statuses.append(r.status_code)
    assert 429 in statuses

    # Streamed body exceeding MAX_REQUEST_BODY_BYTES without Content-Length returns 413
    orig_max = settings.MAX_REQUEST_BODY_BYTES
    settings.MAX_REQUEST_BODY_BYTES = 256
    try:
        async def _chunked_body():
            yield b'{"email":"'
            yield b"a" * 400
            yield b'@example.com"}'

        res = await client.post(
            "/auth/forgot-password",
            content=_chunked_body(),
            headers={"Content-Type": "application/json"},
        )
        assert res.status_code == 413
    finally:
        settings.MAX_REQUEST_BODY_BYTES = orig_max


@pytest.mark.asyncio
async def test_cp4_03_recaptcha_v3_rejects_malformed_missing_fields():
    settings.RECAPTCHA_ENABLED = True
    settings.RECAPTCHA_SECRET_KEY = "test-secret"
    settings.RECAPTCHA_ALLOWED_HOSTNAMES = "app.matchinfluence.com"
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    class _Resp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    def _mock(payload):
        cm = AsyncMock()
        cm.__aenter__.return_value.post = AsyncMock(return_value=_Resp(payload))
        return cm

    malformed_cases = [
        {"success": True, "action": "login", "hostname": "app.matchinfluence.com", "challenge_ts": now_iso},  # missing score
        {"success": True, "score": 0.9, "hostname": "app.matchinfluence.com", "challenge_ts": now_iso},  # missing action
        {"success": True, "score": 0.9, "action": "login", "challenge_ts": now_iso},  # missing hostname
        {"success": True, "score": 0.9, "action": "login", "hostname": "app.matchinfluence.com"},  # missing challenge_ts
    ]
    for case in malformed_cases:
        with patch("app.core.security.httpx.AsyncClient", return_value=_mock(case)):
            assert await verify_recaptcha_token("tok", expected_action="login") is False


@pytest.mark.asyncio
async def test_cp4_04_microsoft_unverified_user_verifies_then_authenticates(
    client: AsyncClient, db_session: AsyncSession
):
    priv, pub = _make_rsa()
    settings.MICROSOFT_OAUTH_ENABLED = True
    settings.MICROSOFT_CLIENT_ID = "ms-cid"
    settings.MICROSOFT_CLIENT_SECRET = "ms-csec"
    settings.MICROSOFT_TENANT_ID = "common"
    settings.REQUIRE_EMAIL_VERIFICATION = True
    tid = "33333333-4444-5555-6666-777777777777"

    try:
        # Step 1: First Microsoft login with unverified preferred_username -> redirected to /verify-email?pending=1
        start1 = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
        q1 = parse_qs(urlparse(start1.headers["location"]).query)
        tok1 = jwt.encode(
            {
                "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
                "aud": "ms-cid",
                "sub": "sub-ms-verify",
                "oid": "oid-ms-verify",
                "tid": tid,
                "preferred_username": "msverify@contoso.com",
                "nonce": q1["nonce"][0],
                "exp": int(time.time()) + 300,
            },
            priv,
            algorithm="RS256",
        )
        set_oidc_test_overrides(token_exchange=AsyncMock(return_value={"id_token": tok1}), signing_key=lambda _p, _t: pub)
        cb1 = await client.get(f"/auth/oauth/microsoft/callback?code=c&state={q1['state'][0]}", follow_redirects=False)
        assert cb1.status_code == 302
        assert "/verify-email?pending=1" in cb1.headers["location"]

        # Step 2: Complete email verification using dispatched token
        verify_token = [
            e for e in client.sent_emails if e["to"] == "msverify@contoso.com" and e["metadata"].get("kind") == "email_verification"
        ][0]["metadata"]["token"]
        ver = await client.post("/auth/verify-email", json={"token": verify_token})
        assert ver.status_code == 200

        # Step 3: Subsequent Microsoft OIDC login succeeds and establishes authenticated session
        start2 = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
        q2 = parse_qs(urlparse(start2.headers["location"]).query)
        tok2 = jwt.encode(
            {
                "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
                "aud": "ms-cid",
                "sub": "sub-ms-verify",
                "oid": "oid-ms-verify",
                "tid": tid,
                "preferred_username": "msverify@contoso.com",
                "nonce": q2["nonce"][0],
                "exp": int(time.time()) + 300,
            },
            priv,
            algorithm="RS256",
        )
        set_oidc_test_overrides(token_exchange=AsyncMock(return_value={"id_token": tok2}), signing_key=lambda _p, _t: pub)
        cb2 = await client.get(f"/auth/oauth/microsoft/callback?code=c&state={q2['state'][0]}", follow_redirects=False)
        assert cb2.status_code == 302
        assert "/verify-email" not in cb2.headers["location"]
        me = await client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "msverify@contoso.com"
        assert me.json()["is_email_verified"] is True
    finally:
        settings.REQUIRE_EMAIL_VERIFICATION = False


@pytest.mark.asyncio
async def test_cp4_05_recoverable_email_outbox_and_https_api_adapter(
    client: AsyncClient, db_session: AsyncSession
):
    # Simulate failed send -> body_text persisted for recovery
    async def _fail(_to, _s, _b, _m):
        raise RuntimeError("transient network error")

    set_test_email_sink(_fail)
    ok = await send_transactional_email("retry@example.com", "Test", "Secret link body", "email_verification", db=db_session)
    assert ok is False

    row = (await db_session.execute(select(EmailOutbox).where(EmailOutbox.recipient_email == "retry@example.com"))).scalar_one()
    assert row.status == "failed"
    assert row.body_text == "Secret link body"
    expired = EmailOutbox(
        recipient_email="expired@example.com",
        subject="Old recovery email",
        body_text="expired fixture content",
        email_kind="password_reset",
        status="failed",
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add(expired)
    await db_session.commit()

    # Retry succeeds and scrubs body_text
    delivered = []

    async def _succeed(to, subj, body, meta):
        delivered.append((to, body))

    set_test_email_sink(_succeed)
    retry_res = await retry_failed_emails(db_session)
    assert retry_res["sent"] == 1
    await db_session.refresh(row)
    assert row.status == "sent"
    assert row.body_text is None
    assert delivered == [("retry@example.com", "Secret link body")]
    await db_session.refresh(expired)
    assert expired.status == "expired"
    assert expired.body_text is None

    # Verify HTTPS email API transport adapter
    set_test_email_sink(None)
    settings.EMAIL_TRANSPORT = "https_api"
    settings.EMAIL_API_URL = "https://api.resend.com/emails"
    settings.EMAIL_API_KEY = "test-api-key"
    try:
        cm = AsyncMock()
        cm.__aenter__.return_value.post = AsyncMock(return_value=AsyncMock(raise_for_status=lambda: None))
        with patch("app.services.email_service.httpx.AsyncClient", return_value=cm):
            sent_https = await send_transactional_email("api@example.com", "Subj", "Hello", "email_verification", db=db_session)
            assert sent_https is True
            cm.__aenter__.return_value.post.assert_called_once()
    finally:
        settings.EMAIL_TRANSPORT = "smtp"
        settings.EMAIL_API_URL = ""
        settings.EMAIL_API_KEY = ""


@pytest.mark.asyncio
async def test_cp4_06_billable_provider_units_accounting(client: AsyncClient, db_session: AsyncSession):
    settings.ENABLE_BACKGROUND_INGESTION = True

    async def _ok_ingest(_db, _target, _plat, _refresh):
        return "ok"

    res = await run_bounded_ingestion_batch(
        db_session,
        trigger="scheduled",
        discovery_candidates=[
            ("youtube", "UC1234567890123456789012"),  # 1 quota unit
            ("youtube", "mkbhd"),  # search + channel = 101 quota units
            ("instagram", "creator_ig"),  # 1 billable profile run
        ],
        ingest_fn=_ok_ingest,
        max_profiles=3,
    )
    assert res["status"] == "completed"
    assert res["attempted"] == 3
    assert res["provider_requests_made"] == 3
    assert res["billable_units_used"] == 103
