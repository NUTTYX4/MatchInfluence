import base64
import hashlib
import logging
import secrets
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWKClient

from app.config import settings

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
MICROSOFT_CONSUMER_TENANT_ID = "9188040d-6c67-4c5b-b112-36a304b66dad"

# Cached PyJWKClient instances per JWKS URL with 1-hour key caching & 10s network timeout
_jwk_clients: Dict[str, PyJWKClient] = {}


@dataclass
class VerifiedOIDCIdentity:
    provider: str  # "google" | "microsoft"
    subject: str  # Stable provider subject (tenant-scoped "{tid}:{oid}" for Microsoft)
    email: Optional[str]
    email_verified: bool
    full_name: str
    tenant_id: Optional[str] = None


_token_exchange_override: Optional[Callable[[str, str, str], Awaitable[Dict[str, Any]]]] = None
_signing_key_override: Optional[Callable[[str, str], Any]] = None


def set_oidc_test_overrides(
    token_exchange: Optional[Callable[[str, str, str], Awaitable[Dict[str, Any]]]] = None,
    signing_key: Optional[Callable[[str, str], Any]] = None,
) -> None:
    global _token_exchange_override, _signing_key_override
    _token_exchange_override = token_exchange
    _signing_key_override = signing_key


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_google_authorize_url(state: str, nonce: str, code_challenge: str) -> str:
    if not settings.GOOGLE_OAUTH_ENABLED or not settings.GOOGLE_CLIENT_ID:
        raise ValueError("Google OAuth is not enabled.")
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def build_microsoft_authorize_url(state: str, nonce: str, code_challenge: str) -> str:
    if not settings.MICROSOFT_OAUTH_ENABLED or not settings.MICROSOFT_CLIENT_ID:
        raise ValueError("Microsoft Entra ID OAuth is not enabled.")
    tenant = settings.MICROSOFT_TENANT_ID.strip() or "common"
    auth_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize"
    params = {
        "client_id": settings.MICROSOFT_CLIENT_ID,
        "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
        "response_type": "code",
        "response_mode": "query",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{auth_url}?{urlencode(params)}"


async def _exchange_code(provider: str, code: str, code_verifier: str) -> Dict[str, Any]:
    if _token_exchange_override is not None:
        return await _token_exchange_override(provider, code, code_verifier)

    if provider == "google":
        if not settings.GOOGLE_OAUTH_ENABLED or not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
            raise ValueError("Google OAuth credentials are not configured.")
        token_url = GOOGLE_TOKEN_URL
        data = {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "code": code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        }
    elif provider == "microsoft":
        if not settings.MICROSOFT_OAUTH_ENABLED or not settings.MICROSOFT_CLIENT_ID or not settings.MICROSOFT_CLIENT_SECRET:
            raise ValueError("Microsoft Entra ID OAuth credentials are not configured.")
        tenant = settings.MICROSOFT_TENANT_ID.strip() or "common"
        token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
        data = {
            "client_id": settings.MICROSOFT_CLIENT_ID,
            "client_secret": settings.MICROSOFT_CLIENT_SECRET,
            "code": code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
            "scope": "openid email profile",
        }
    else:
        raise ValueError(f"Unsupported OIDC provider: {provider}")

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
        resp = await client.post(token_url, data=data)
        resp.raise_for_status()
        return resp.json()


def _get_signing_key(provider: str, raw_id_token: str) -> Any:
    if _signing_key_override is not None:
        return _signing_key_override(provider, raw_id_token)

    if provider == "google":
        jwks_url = GOOGLE_JWKS_URL
    elif provider == "microsoft":
        tenant = settings.MICROSOFT_TENANT_ID.strip() or "common"
        jwks_url = f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys"
    else:
        raise ValueError(f"Unsupported OIDC provider: {provider}")

    client = _jwk_clients.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600, timeout=10)
        _jwk_clients[jwks_url] = client
    return client.get_signing_key_from_jwt(raw_id_token).key


def verify_google_id_token(raw_id_token: str, expected_nonce: Optional[str]) -> VerifiedOIDCIdentity:
    if not settings.GOOGLE_CLIENT_ID:
        raise ValueError("Google OAuth client ID is not configured.")

    signing_key = _get_signing_key("google", raw_id_token)
    claims = jwt.decode(
        raw_id_token,
        signing_key,
        algorithms=["RS256"],
        audience=settings.GOOGLE_CLIENT_ID,
        options={"require": ["exp", "iss", "aud", "sub"]},
    )

    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise ValueError("Invalid Google token issuer.")
    if expected_nonce is not None and claims.get("nonce") != expected_nonce:
        raise ValueError("Google token nonce mismatch.")

    sub = str(claims.get("sub", "")).strip()
    email = str(claims.get("email", "")).strip().lower() or None
    email_verified = bool(claims.get("email_verified", False))
    if not sub:
        raise ValueError("Google ID token missing required subject claim.")

    full_name = str(claims.get("name") or (email.split("@")[0] if email else "Google User")).strip()
    return VerifiedOIDCIdentity(
        provider="google",
        subject=sub,
        email=email,
        email_verified=email_verified,
        full_name=full_name,
    )


def verify_microsoft_id_token(raw_id_token: str, expected_nonce: Optional[str]) -> VerifiedOIDCIdentity:
    """
    Validate Microsoft Entra ID v2.0 ID token per official Entra OIDC rules:
    - Verifies RS256 signature, audience, expiry, exact tenant issuer, and nonce.
    - Scopes identity uniqueness by `{tid}:{oid}` (or `{tid}:{sub}` fallback).
    - NEVER automatically trusts `preferred_username` as a verified email address.
    """
    if not settings.MICROSOFT_CLIENT_ID:
        raise ValueError("Microsoft Entra ID client ID is not configured.")

    signing_key = _get_signing_key("microsoft", raw_id_token)
    claims = jwt.decode(
        raw_id_token,
        signing_key,
        algorithms=["RS256"],
        audience=settings.MICROSOFT_CLIENT_ID,
        options={"require": ["exp", "iss", "aud", "sub", "tid"]},
    )

    tid = str(claims.get("tid", "")).strip()
    if not tid:
        raise ValueError("Microsoft ID token missing tenant ID (tid).")

    configured_tenant = settings.MICROSOFT_TENANT_ID.strip()
    allowed_tenants = settings.allowed_microsoft_tenants
    if configured_tenant not in {"common", "organizations", "consumers"} and tid != configured_tenant:
        raise ValueError("Microsoft token tenant does not match configured tenant.")
    if configured_tenant == "organizations" and tid == MICROSOFT_CONSUMER_TENANT_ID:
        raise ValueError("Personal Microsoft accounts are not allowed for this configuration.")
    if configured_tenant == "consumers" and tid != MICROSOFT_CONSUMER_TENANT_ID:
        raise ValueError("Organizational Microsoft accounts are not allowed for this configuration.")
    if allowed_tenants and tid not in allowed_tenants:
        raise ValueError("Microsoft tenant is not in the allowed tenant list.")

    expected_iss = f"https://login.microsoftonline.com/{tid}/v2.0"
    if claims.get("iss") != expected_iss:
        raise ValueError("Invalid Microsoft token issuer.")

    if expected_nonce is not None and claims.get("nonce") != expected_nonce:
        raise ValueError("Microsoft token nonce mismatch.")

    raw_oid = str(claims.get("oid") or claims.get("sub") or "").strip()
    if not raw_oid:
        raise ValueError("Microsoft ID token missing stable object identifier.")
    # Tenant-scoped subject prevents cross-tenant identity collision
    tenant_scoped_subject = f"{tid}:{raw_oid}"

    # Strict email claim handling: never auto-trust preferred_username as verified email
    explicit_email = str(claims.get("email") or "").strip().lower()
    fallback_upn = str(claims.get("preferred_username") or "").strip().lower()
    email = explicit_email if "@" in explicit_email else (fallback_upn if "@" in fallback_upn else None)

    if explicit_email and "@" in explicit_email:
        if "email_verified" in claims:
            email_verified = bool(claims["email_verified"])
        elif "xms_edov" in claims:
            email_verified = bool(claims["xms_edov"])
        else:
            email_verified = False
    else:
        # preferred_username is mutable and not guaranteed verified email
        email_verified = False

    full_name = str(claims.get("name") or (email.split("@")[0] if email else "Microsoft User")).strip()
    return VerifiedOIDCIdentity(
        provider="microsoft",
        subject=tenant_scoped_subject,
        email=email,
        email_verified=email_verified,
        full_name=full_name,
        tenant_id=tid,
    )


async def complete_oidc_exchange(
    provider: str,
    code: str,
    code_verifier: str,
    expected_nonce: str,
) -> VerifiedOIDCIdentity:
    token_response = await _exchange_code(provider, code, code_verifier)
    raw_id_token = token_response.get("id_token")
    if not raw_id_token:
        raise ValueError(f"{provider.capitalize()} token response did not contain an id_token.")

    if provider == "google":
        return verify_google_id_token(raw_id_token, expected_nonce)
    if provider == "microsoft":
        return verify_microsoft_id_token(raw_id_token, expected_nonce)
    raise ValueError(f"Unsupported OIDC provider: {provider}")
