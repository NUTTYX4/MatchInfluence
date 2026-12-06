import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import bcrypt
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import is_legacy_bcrypt_hash, rate_limiter
from app.models.user import AuthToken, OAuthIdentity, User, UserSession


def _csrf_headers(client: AsyncClient) -> dict:
    tok = client.cookies.get("csrf_token", "")
    return {"X-CSRF-Token": tok}


def _generate_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@pytest.mark.asyncio
async def test_registration_verification_login_logout_and_security_headers(client: AsyncClient, db_session: AsyncSession):
    # Weak password rejected
    weak_res = await client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "short", "full_name": "Alice"},
    )
    assert weak_res.status_code == 422

    # Valid registration
    reg = await client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword123", "full_name": "Alice"},
    )
    assert reg.status_code == 201
    assert reg.headers.get("X-Content-Type-Options") == "nosniff"
    assert reg.headers.get("X-Frame-Options") == "DENY"

    # Duplicate email returns 409
    dup = await client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword123", "full_name": "Alice"},
    )
    assert dup.status_code == 409

    # Email verification token was sent via email service
    verify_emails = [e for e in client.sent_emails if e["metadata"].get("kind") == "email_verification"]
    assert len(verify_emails) == 1
    raw_verify_token = verify_emails[0]["metadata"]["token"]

    # Verify email succeeds once and rejects reuse
    ver1 = await client.post("/auth/verify-email", json={"token": raw_verify_token})
    assert ver1.status_code == 200
    ver2 = await client.post("/auth/verify-email", json={"token": raw_verify_token})
    assert ver2.status_code == 400

    # Login sets cookies and returns profile
    login = await client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123", "remember_me": True},
    )
    assert login.status_code == 200
    assert login.json()["profile"]["is_email_verified"] is True
    assert client.cookies.get("access_token")
    assert client.cookies.get("refresh_token")
    assert client.cookies.get("csrf_token")

    # Remember-me extends session > 15 days
    sess_res = await db_session.execute(select(UserSession))
    sess = sess_res.scalar_one()
    assert sess.is_remember_me is True
    assert (sess.expires_at - sess.created_at) > timedelta(days=20)

    # /auth/me works
    me = await client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # CSRF enforced on PUT /auth/me
    bad_csrf = await client.put("/auth/me", json={"full_name": "Alice Updated"})
    assert bad_csrf.status_code == 403

    good_csrf = await client.put(
        "/auth/me",
        json={"full_name": "Alice Updated", "avatar_url": "https://example.com/a.png"},
        headers=_csrf_headers(client),
    )
    assert good_csrf.status_code == 200
    assert good_csrf.json()["full_name"] == "Alice Updated"

    # Reject unsafe avatar URL (javascript:)
    bad_avatar = await client.put(
        "/auth/me",
        json={"avatar_url": "javascript:alert(1)"},
        headers=_csrf_headers(client),
    )
    assert bad_avatar.status_code == 422

    # Logout revokes session server-side
    saved_access = client.cookies.get("access_token")
    logout = await client.post("/auth/logout", headers=_csrf_headers(client))
    assert logout.status_code == 200

    # Replaying old access cookie after logout MUST fail
    replay = await client.get("/auth/me", cookies={"access_token": saved_access})
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_legacy_bcrypt_transparent_upgrade_to_argon2id(client: AsyncClient, db_session: AsyncSession):
    legacy_hash = bcrypt.hashpw(b"LegacyPass123!", bcrypt.gensalt()).decode("utf-8")
    user = User(email="legacy@example.com", hashed_password=legacy_hash, full_name="Legacy User")
    db_session.add(user)
    await db_session.commit()

    res = await client.post("/auth/login", json={"email": "legacy@example.com", "password": "LegacyPass123!"})
    assert res.status_code == 200

    await db_session.refresh(user)
    assert not is_legacy_bcrypt_hash(user.hashed_password)
    assert user.hashed_password.startswith("$argon2id$")


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_family_revocation(client: AsyncClient):
    await client.post("/auth/register", json={"email": "rot@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "rot@example.com", "password": "StrongPassword123"})

    old_refresh = client.cookies.get("refresh_token")
    csrf1 = client.cookies.get("csrf_token")

    # Rotate refresh token
    r1 = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf1})
    assert r1.status_code == 200
    new_refresh = client.cookies.get("refresh_token")
    csrf2 = client.cookies.get("csrf_token")
    assert new_refresh != old_refresh

    # Simulate attacker replaying OLD refresh token -> revokes ENTIRE session family
    client.cookies.set("refresh_token", old_refresh, path="/auth")
    reuse = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf2})
    assert reuse.status_code == 401

    # Even the legitimate rotated token is now revoked
    client.cookies.set("refresh_token", new_refresh, path="/auth")
    after_revoke = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf2})
    assert after_revoke.status_code == 401


@pytest.mark.asyncio
async def test_password_recovery_generic_expiry_reuse_and_session_revocation(
    client: AsyncClient, db_session: AsyncSession
):
    await client.post("/auth/register", json={"email": "rec@example.com", "password": "OldPassword123"})
    await client.post("/auth/login", json={"email": "rec@example.com", "password": "OldPassword123"})
    old_access = client.cookies.get("access_token")

    # Unknown email returns same generic response (anti-enumeration, no token in body)
    unknown = await client.post("/auth/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200
    assert "recovery_token" not in unknown.json()

    known = await client.post("/auth/forgot-password", json={"email": "rec@example.com"})
    assert known.status_code == 200
    assert "recovery_token" not in known.json()
    assert known.json()["message"] == unknown.json()["message"]

    reset_emails = [e for e in client.sent_emails if e["metadata"].get("kind") == "password_reset"]
    assert len(reset_emails) == 1
    raw_token = reset_emails[0]["metadata"]["token"]

    # Arbitrary fake token rejected (fixes critical baseline vulnerability)
    fake_reset = await client.post(
        "/auth/reset-password",
        json={"token": "REC-MI-9921-X5-FAKE-TOKEN", "new_password": "NewPassword123"},
    )
    assert fake_reset.status_code == 400

    # Valid reset succeeds, revokes all prior sessions, and blocks reuse
    ok_reset = await client.post(
        "/auth/reset-password",
        json={"token": raw_token, "new_password": "NewPassword123"},
    )
    assert ok_reset.status_code == 200

    reuse_reset = await client.post(
        "/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword123"},
    )
    assert reuse_reset.status_code == 400

    # Prior access session was revoked
    old_me = await client.get("/auth/me", cookies={"access_token": old_access})
    assert old_me.status_code == 401

    # Expired token rejected
    await client.post("/auth/forgot-password", json={"email": "rec@example.com"})
    exp_token = [e for e in client.sent_emails if e["metadata"].get("kind") == "password_reset"][-1]["metadata"]["token"]
    tok_res = await db_session.execute(select(AuthToken).where(AuthToken.token_type == "password_reset").order_by(AuthToken.created_at.desc()))
    latest_tok = tok_res.scalars().first()
    latest_tok.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db_session.commit()

    expired_res = await client.post(
        "/auth/reset-password",
        json={"token": exp_token, "new_password": "ExpiredPass123"},
    )
    assert expired_res.status_code == 400


@pytest.mark.asyncio
async def test_recaptcha_verification_and_rate_limiting(client: AsyncClient):
    settings.RECAPTCHA_ENABLED = True
    settings.RECAPTCHA_SECRET_KEY = "test-recaptcha-secret"

    class _FakeResp:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def _mock_client_factory(payload: dict):
        cm = AsyncMock()
        cm.__aenter__.return_value.post = AsyncMock(return_value=_FakeResp(payload))
        return cm

    # Hardcoded bypass strings MUST fail
    with patch("app.core.security.httpx.AsyncClient", return_value=_mock_client_factory({"success": False})):
        bad = await client.post(
            "/auth/register",
            json={
                "email": "bot@example.com",
                "password": "StrongPassword123",
                "recaptcha_token": "dev_bypass",
            },
        )
        assert bad.status_code == 400

    # Valid verification passes (includes mandatory reCAPTCHA v3 fields)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with patch(
        "app.core.security.httpx.AsyncClient",
        return_value=_mock_client_factory(
            {
                "success": True,
                "score": 0.9,
                "action": "register",
                "hostname": "localhost",
                "challenge_ts": now_iso,
            }
        ),
    ):
        good = await client.post(
            "/auth/register",
            json={
                "email": "human@example.com",
                "password": "StrongPassword123",
                "recaptcha_token": "real-token",
            },
        )
        assert good.status_code == 201

    settings.RECAPTCHA_ENABLED = False
    rate_limiter.reset()

    # Rate limit triggers 429 on repeated forgot-password requests
    statuses = []
    for _ in range(6):
        r = await client.post("/auth/forgot-password", json={"email": "human@example.com"})
        statuses.append(r.status_code)
    assert 429 in statuses


@pytest.mark.asyncio
async def test_google_and_microsoft_oidc_flows_and_validation(client: AsyncClient, db_session: AsyncSession):
    from app.services.oidc_service import set_oidc_test_overrides

    priv, pub = _generate_rsa_keypair()
    settings.GOOGLE_OAUTH_ENABLED = True
    settings.GOOGLE_CLIENT_ID = "google-test-client-id"
    settings.GOOGLE_CLIENT_SECRET = "google-test-secret"
    settings.MICROSOFT_OAUTH_ENABLED = True
    settings.MICROSOFT_CLIENT_ID = "ms-test-client-id"
    settings.MICROSOFT_CLIENT_SECRET = "ms-test-secret"
    settings.MICROSOFT_TENANT_ID = "common"

    # --- Google OIDC ---
    start = await client.get("/auth/oauth/google/start", follow_redirects=False)
    assert start.status_code == 302
    assert "accounts.google.com" in start.headers["location"]
    from urllib.parse import parse_qs, urlparse

    q = parse_qs(urlparse(start.headers["location"]).query)
    state = q["state"][0]
    nonce = q["nonce"][0]

    google_id_token = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "aud": "google-test-client-id",
            "sub": "google-sub-12345",
            "email": "guser@example.com",
            "email_verified": True,
            "name": "Google User",
            "nonce": nonce,
            "exp": int(time.time()) + 300,
        },
        priv,
        algorithm="RS256",
    )

    async def _exchange(provider: str, code: str, verifier: str):
        if provider == "google":
            return {"id_token": google_id_token}
        return {"id_token": ms_id_token}

    set_oidc_test_overrides(token_exchange=_exchange, signing_key=lambda _p, _t: pub)

    cb = await client.get(
        f"/auth/oauth/google/callback?code=authcode&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    me = await client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "guser@example.com"

    # --- Microsoft Entra ID OIDC ---
    ms_start = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
    assert ms_start.status_code == 302
    assert "login.microsoftonline.com" in ms_start.headers["location"]
    mq = parse_qs(urlparse(ms_start.headers["location"]).query)
    ms_state = mq["state"][0]
    ms_nonce = mq["nonce"][0]
    tenant_id = "11111111-2222-3333-4444-555555555555"

    ms_id_token = jwt.encode(
        {
            "iss": f"https://login.microsoftonline.com/{tenant_id}/v2.0",
            "aud": "ms-test-client-id",
            "sub": "ms-sub-999",
            "oid": "ms-oid-999",
            "tid": tenant_id,
            "email": "muser@contoso.com",
            "xms_edov": True,
            "name": "Microsoft User",
            "nonce": ms_nonce,
            "exp": int(time.time()) + 300,
        },
        priv,
        algorithm="RS256",
    )

    ms_cb = await client.get(
        f"/auth/oauth/microsoft/callback?code=mscode&state={ms_state}",
        follow_redirects=False,
    )
    assert ms_cb.status_code == 302
    me2 = await client.get("/auth/me")
    assert me2.status_code == 200
    assert me2.json()["email"] == "muser@contoso.com"

    # Invalid nonce rejected
    ms_start_bad = await client.get("/auth/oauth/microsoft/start", follow_redirects=False)
    bmq = parse_qs(urlparse(ms_start_bad.headers["location"]).query)
    bad_cb = await client.get(
        f"/auth/oauth/microsoft/callback?code=mscode&state={bmq['state'][0]}",
        follow_redirects=False,
    )
    assert bad_cb.status_code == 401

    # Verify OAuthIdentity rows persisted with stable tenant-scoped subjects
    identities = (await db_session.execute(select(OAuthIdentity))).scalars().all()
    assert {(i.provider, i.provider_subject) for i in identities} == {
        ("google", "google-sub-12345"),
        ("microsoft", f"{tenant_id}:ms-oid-999"),
    }


@pytest.mark.asyncio
async def test_authorization_cross_user_isolation_and_protected_ingestion(client: AsyncClient):
    # Unauthenticated requests rejected
    assert (await client.get("/campaigns")).status_code == 401
    assert (await client.get("/influencers")).status_code == 401
    assert (await client.post("/influencers/ingest", json={"target_id": "mkbhd", "platform": "youtube"})).status_code == 401

    # User A registers, logs in, creates campaign
    await client.post("/auth/register", json={"email": "usera@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "usera@example.com", "password": "StrongPassword123"})

    # Normal user cannot call /influencers/ingest -> 403
    no_admin = await client.post(
        "/influencers/ingest",
        json={"target_id": "mkbhd", "platform": "youtube"},
        headers=_csrf_headers(client),
    )
    assert no_admin.status_code == 403

    camp_res = await client.post(
        "/campaigns",
        json={"niche": "AI SaaS", "audience": "CTOs", "budget": 5000, "currency": "USD", "target_reach": 50000},
        headers=_csrf_headers(client),
    )
    assert camp_res.status_code == 201
    camp_id = camp_res.json()["id"]

    # User B logs in and tries to access User A's campaign analytics & match
    await client.post("/auth/logout", headers=_csrf_headers(client))
    await client.post("/auth/register", json={"email": "userb@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "userb@example.com", "password": "StrongPassword123"})

    cross_analytics = await client.get(f"/campaigns/{camp_id}/analytics")
    assert cross_analytics.status_code == 404

    cross_match = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5},
        headers=_csrf_headers(client),
    )
    assert cross_match.status_code == 404
