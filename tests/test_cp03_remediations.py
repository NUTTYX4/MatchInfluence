import asyncio
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import Settings, settings
from app.core.security import (
    BoundedRateLimiter,
    cleanup_expired_auth_records,
    client_ip,
    verify_recaptcha_token,
)
from app.database import get_db
from app.main import app
from app.models.influencer import EmailOutbox, IngestionJob
from app.models.user import AuthToken, User, UserSession
from app.services.batch_ingestion import run_bounded_ingestion_batch
from app.services.email_service import set_test_email_sink
from app.services.oidc_service import set_oidc_test_overrides
from tests.conftest import BASE_DB_URL


def _make_rsa():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def test_ext03_production_config_enforcement():
    base_valid = dict(
        _env_file=None,
        ENVIRONMENT="production",
        JWT_SECRET_KEY="a" * 40,
        DATABASE_URL="postgresql+asyncpg://user:pass@db.prod.internal:5432/matchinfluence",
        SQL_ECHO=False,
        COOKIE_SECURE=True,
        CSRF_ENABLED=True,
        RATE_LIMIT_ENABLED=True,
        REQUIRE_EMAIL_VERIFICATION=True,
        SMTP_HOST="smtp.postmarkapp.com",
        SMTP_FROM_EMAIL="no-reply@matchinfluence.com",
        FRONTEND_URL="https://app.matchinfluence.com",
        ALLOWED_ORIGINS="https://app.matchinfluence.com",
        RECAPTCHA_ENABLED=True,
        RECAPTCHA_SITE_KEY="site-key-123",
        RECAPTCHA_SECRET_KEY="secret-key-123",
    )
    # Valid prod config passes
    Settings(**base_valid).validate_production_startup()

    # Missing email verification, CSRF, rate limiting, SMTP, or HTTP origin MUST fail
    for override in [
        {"REQUIRE_EMAIL_VERIFICATION": False},
        {"CSRF_ENABLED": False},
        {"RATE_LIMIT_ENABLED": False},
        {"COOKIE_SECURE": False},
        {"SMTP_HOST": ""},
        {"FRONTEND_URL": "http://localhost:5173"},
        {"ALLOWED_ORIGINS": "*"},
        {"RECAPTCHA_ENABLED": False, "ALLOW_RECAPTCHA_DISABLED_IN_PROD": False},
        {"GOOGLE_OAUTH_ENABLED": True, "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""},
        {
            "MICROSOFT_OAUTH_ENABLED": True,
            "MICROSOFT_CLIENT_ID": "cid",
            "MICROSOFT_CLIENT_SECRET": "csec",
            "MICROSOFT_REDIRECT_URI": "http://insecure.local/callback",
        },
    ]:
        bad = {**base_valid, **override}
        with pytest.raises(RuntimeError):
            Settings(**bad).validate_production_startup()


@pytest.mark.asyncio
async def test_ext02_recaptcha_v3_action_hostname_freshness_and_public_config(client: AsyncClient):
    settings.RECAPTCHA_ENABLED = True
    settings.RECAPTCHA_SITE_KEY = "public-site-key-v3"
    settings.RECAPTCHA_SECRET_KEY = "secret-key-v3"
    settings.RECAPTCHA_ALLOWED_HOSTNAMES = "app.matchinfluence.com"

    cfg = await client.get("/auth/config")
    assert cfg.status_code == 200
    assert cfg.json()["recaptcha_enabled"] is True
    assert cfg.json()["recaptcha_site_key"] == "public-site-key-v3"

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

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    stale_iso = (datetime.now(timezone.utc) - timedelta(seconds=300)).isoformat().replace("+00:00", "Z")

    # Wrong action rejected
    with patch("app.core.security.httpx.AsyncClient", return_value=_mock({"success": True, "score": 0.9, "action": "register", "hostname": "app.matchinfluence.com", "challenge_ts": now_iso})):
        assert await verify_recaptcha_token("tok", expected_action="login") is False

    # Wrong hostname rejected
    with patch("app.core.security.httpx.AsyncClient", return_value=_mock({"success": True, "score": 0.9, "action": "login", "hostname": "evil.example.com", "challenge_ts": now_iso})):
        assert await verify_recaptcha_token("tok", expected_action="login") is False

    # Stale challenge_ts rejected
    with patch("app.core.security.httpx.AsyncClient", return_value=_mock({"success": True, "score": 0.9, "action": "login", "hostname": "app.matchinfluence.com", "challenge_ts": stale_iso})):
        assert await verify_recaptcha_token("tok", expected_action="login") is False

    # Valid fresh v3 response passes
    with patch("app.core.security.httpx.AsyncClient", return_value=_mock({"success": True, "score": 0.9, "action": "login", "hostname": "app.matchinfluence.com", "challenge_ts": now_iso})):
        assert await verify_recaptcha_token("tok", expected_action="login") is True


@pytest.mark.asyncio
async def test_ext04_concurrent_refresh_and_recovery_atomicity_and_idle_timeout(
    client: AsyncClient, db_session: AsyncSession
):
    await client.post("/auth/register", json={"email": "conc@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "conc@example.com", "password": "StrongPassword123"})
    refresh_cookie = client.cookies.get("refresh_token")
    csrf_cookie = client.cookies.get("csrf_token")

    # Use independent DB sessions per request to test true PostgreSQL FOR UPDATE serialization
    eng = create_async_engine(BASE_DB_URL, poolclass=NullPool)
    sf = async_sessionmaker(bind=eng, expire_on_commit=False, class_=AsyncSession)

    async def _independent_db():
        async with sf() as s:
            yield s

    app.dependency_overrides[get_db] = _independent_db
    try:
        async def _do_refresh():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
                c.cookies.set("refresh_token", refresh_cookie, path="/auth")
                c.cookies.set("csrf_token", csrf_cookie, path="/")
                return await c.post("/auth/refresh", headers={"X-CSRF-Token": csrf_cookie})

        r1, r2 = await asyncio.gather(_do_refresh(), _do_refresh())
        assert sorted([r1.status_code, r2.status_code]) == [200, 401]

        # Concurrent password reset with same single-use token -> strictly 1 succeeds, 1 fails
        await client.post("/auth/forgot-password", json={"email": "conc@example.com"})
        raw_reset = [e for e in client.sent_emails if e["metadata"].get("kind") == "password_reset"][-1]["metadata"]["token"]

        async def _do_reset():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
                return await c.post("/auth/reset-password", json={"token": raw_reset, "new_password": "NewPassword456"})

        rs1, rs2 = await asyncio.gather(_do_reset(), _do_reset())
        assert sorted([rs1.status_code, rs2.status_code]) == [200, 400]
    finally:
        await eng.dispose()

    # Restore shared fixture override and verify idle timeout + cleanup
    async def _restore_db():
        yield db_session

    app.dependency_overrides[get_db] = _restore_db
    await client.post("/auth/login", json={"email": "conc@example.com", "password": "NewPassword456"})
    sess = (await db_session.execute(select(UserSession).where(UserSession.revoked_at.is_(None)))).scalars().first()
    sess.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=settings.SESSION_IDLE_TIMEOUT_MINUTES + 5)
    await db_session.commit()

    idle_me = await client.get("/auth/me")
    assert idle_me.status_code == 401

    # Expired records cleanup
    sess.expires_at = datetime.now(timezone.utc) - timedelta(days=10)
    await db_session.commit()
    cleaned = await cleanup_expired_auth_records(db_session, retention_days=7)
    assert cleaned["sessions_deleted"] >= 1


@pytest.mark.asyncio
async def test_ext05_oidc_disabled_cancelled_unverified_preferred_username_and_no_silent_link(
    client: AsyncClient, db_session: AsyncSession
):
    # Disabled provider returns 503
    settings.GOOGLE_OAUTH_ENABLED = False
    assert (await client.get("/auth/oauth/google/start", follow_redirects=False)).status_code == 503

    # OAuth user cancellation redirects cleanly to /?auth_error=oauth_cancelled
    cancel = await client.get("/auth/oauth/microsoft/callback?error=access_denied", follow_redirects=False)
    assert cancel.status_code == 302
    assert "auth_error=oauth_cancelled" in cancel.headers["location"]

    # Microsoft preferred_username MUST NOT be trusted as verified email
    priv, pub = _make_rsa()
    settings.MICROSOFT_OAUTH_ENABLED = True
    settings.MICROSOFT_CLIENT_ID = "ms-cid"
    settings.MICROSOFT_CLIENT_SECRET = "ms-csec"
    settings.MICROSOFT_TENANT_ID = "common"

    start = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
    q = parse_qs(urlparse(start.headers["location"]).query)
    tid = "22222222-3333-4444-5555-666666666666"
    ms_token = jwt.encode(
        {
            "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
            "aud": "ms-cid",
            "sub": "sub-upn-only",
            "oid": "oid-upn-only",
            "tid": tid,
            "preferred_username": "upnuser@contoso.com",
            "nonce": q["nonce"][0],
            "exp": int(time.time()) + 300,
        },
        priv,
        algorithm="RS256",
    )

    async def _ex(_p, _c, _v):
        return {"id_token": ms_token}

    set_oidc_test_overrides(token_exchange=_ex, signing_key=lambda _p, _t: pub)
    cb = await client.get(f"/auth/oauth/microsoft/callback?code=c&state={q['state'][0]}", follow_redirects=False)
    assert cb.status_code == 302

    user = (await db_session.execute(select(User).where(User.email == "upnuser@contoso.com"))).scalar_one()
    assert user.is_email_verified is False
    # Verification email was dispatched for unverified Microsoft user
    assert any(e["to"] == "upnuser@contoso.com" and e["metadata"].get("kind") == "email_verification" for e in client.sent_emails)

    # Existing local user MUST NOT be silently linked when ALLOW_VERIFIED_EMAIL_AUTO_LINK=False
    await client.post("/auth/register", json={"email": "existing@example.com", "password": "StrongPassword123"})
    start2 = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
    q2 = parse_qs(urlparse(start2.headers["location"]).query)
    ms_token2 = jwt.encode(
        {
            "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
            "aud": "ms-cid",
            "sub": "sub-collide",
            "oid": "oid-collide",
            "tid": tid,
            "email": "existing@example.com",
            "xms_edov": True,
            "nonce": q2["nonce"][0],
            "exp": int(time.time()) + 300,
        },
        priv,
        algorithm="RS256",
    )
    set_oidc_test_overrides(token_exchange=AsyncMock(return_value={"id_token": ms_token2}), signing_key=lambda _p, _t: pub)
    cb2 = await client.get(f"/auth/oauth/microsoft/callback?code=c&state={q2['state'][0]}", follow_redirects=False)
    assert cb2.status_code == 409


@pytest.mark.asyncio
async def test_ext06_bounded_rate_limiter_proxy_ip_and_request_size(client: AsyncClient):
    limiter = BoundedRateLimiter(max_buckets=100)
    for i in range(150):
        limiter.check(f"key:{i}", max_requests=5, window_seconds=60)
    assert limiter.bucket_count() <= 100

    # Retry-After header returned on 429
    from fastapi import HTTPException
    limiter.check("burst", max_requests=1, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        limiter.check("burst", max_requests=1, window_seconds=60)
    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) >= 1

    # Oversized Content-Length rejected with 413
    big = await client.post(
        "/auth/forgot-password",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(settings.MAX_REQUEST_BODY_BYTES + 10)},
    )
    assert big.status_code == 413


@pytest.mark.asyncio
async def test_ext07_email_outbox_tracks_delivery_failure_and_invalidates_prior_tokens(
    client: AsyncClient, db_session: AsyncSession
):
    async def _failing_sink(_to, _subj, _body, _meta):
        raise RuntimeError("SMTP connection refused")

    set_test_email_sink(_failing_sink)
    reg = await client.post("/auth/register", json={"email": "mailfail@example.com", "password": "StrongPassword123"})
    assert reg.status_code == 201
    assert reg.json()["verification_email_dispatched"] is False

    outbox = (await db_session.execute(select(EmailOutbox).where(EmailOutbox.recipient_email == "mailfail@example.com"))).scalar_one()
    assert outbox.status == "failed"
    assert "SMTP connection refused" in (outbox.last_error or "")
    assert outbox.body_text is None

    # Resend invalidates prior unused verification token
    sent = []

    async def _ok_sink(to, subj, body, meta):
        sent.append(meta)

    set_test_email_sink(_ok_sink)
    await client.post("/auth/resend-verification", json={"email": "mailfail@example.com"})
    tokens = (
        await db_session.execute(select(AuthToken).where(AuthToken.token_type == "email_verification").order_by(AuthToken.created_at.asc()))
    ).scalars().all()
    assert len(tokens) == 2
    assert tokens[0].used_at is not None  # Prior token invalidated
    assert tokens[1].used_at is None


@pytest.mark.asyncio
async def test_ext08_dedicated_advisory_lock_prevents_overlap_and_counts_retries(
    client: AsyncClient, db_session: AsyncSession
):
    settings.ENABLE_BACKGROUND_INGESTION = True
    eng = create_async_engine(BASE_DB_URL, poolclass=NullPool)
    sf = async_sessionmaker(bind=eng, expire_on_commit=False, class_=AsyncSession)

    started_evt = asyncio.Event()
    release_evt = asyncio.Event()

    async def _slow_ingest(_db, _target, _plat, _refresh):
        started_evt.set()
        await release_evt.wait()
        return "ok"

    try:
        async with sf() as db1, sf() as db2:
            task1 = asyncio.create_task(
                run_bounded_ingestion_batch(
                    db1,
                    trigger="scheduled",
                    discovery_candidates=[("instagram", "u1")],
                    ingest_fn=_slow_ingest,
                    max_profiles=1,
                    lock_engine=eng,
                )
            )
            await asyncio.wait_for(started_evt.wait(), timeout=5.0)

            # Second overlapping job MUST be skipped with exit_code=2
            res2 = await run_bounded_ingestion_batch(
                db2,
                trigger="scheduled",
                discovery_candidates=[("instagram", "u2")],
                ingest_fn=_slow_ingest,
                max_profiles=1,
                lock_engine=eng,
            )
            assert res2["status"] == "skipped"
            assert res2["exit_code"] == 2

            release_evt.set()
            res1 = await task1
            assert res1["status"] == "completed"
            assert res1["provider_requests_made"] == 1

            # Verify retries are counted in provider_requests_made and deadline failure returns exit_code=1
            async def _always_fail(_db, _target, _plat, _refresh):
                raise RuntimeError("upstream 503")

            res_fail = await run_bounded_ingestion_batch(
                db1,
                trigger="scheduled",
                discovery_candidates=[("instagram", "u3")],
                ingest_fn=_always_fail,
                max_profiles=1,
                lock_engine=eng,
            )
            assert res_fail["status"] == "failed"
            assert res_fail["exit_code"] == 1
            assert res_fail["provider_requests_made"] == 3  # 1 initial + 2 retries counted
    finally:
        await eng.dispose()
