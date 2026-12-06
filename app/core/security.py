import asyncio
import hashlib
import hmac
import logging
import math
import re
import secrets
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Optional

import bcrypt
import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import AuthToken, User, UserSession

logger = logging.getLogger(__name__)

_argon2_hasher = PasswordHasher()
_password_hash_sem: Optional[asyncio.Semaphore] = None


def _get_password_hash_sem() -> asyncio.Semaphore:
    global _password_hash_sem
    if _password_hash_sem is None:
        _password_hash_sem = asyncio.Semaphore(max(1, settings.PASSWORD_HASH_MAX_CONCURRENCY))
    return _password_hash_sem


EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+$")
MAX_AVATAR_BYTES = 512 * 1024  # 512 KB base64 payload limit


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ==========================================
# Password Hashing (Argon2id + Legacy bcrypt, Concurrency-Bounded)
# ==========================================

def get_password_hash(password: str) -> str:
    return _argon2_hasher.hash(password)


async def get_password_hash_async(password: str) -> str:
    async with _get_password_hash_sem():
        return await asyncio.to_thread(_argon2_hasher.hash, password)


def is_legacy_bcrypt_hash(hashed_password: str) -> bool:
    return hashed_password.startswith(("$2a$", "$2b$", "$2y$"))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False
    if is_legacy_bcrypt_hash(hashed_password):
        try:
            return bcrypt.checkpw(
                plain_password.encode("utf-8")[:72],
                hashed_password.encode("utf-8"),
            )
        except ValueError:
            return False
    try:
        return _argon2_hasher.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


async def verify_password_async(plain_password: str, hashed_password: str) -> bool:
    async with _get_password_hash_sem():
        return await asyncio.to_thread(verify_password, plain_password, hashed_password)


def password_needs_rehash(hashed_password: str) -> bool:
    if is_legacy_bcrypt_hash(hashed_password):
        return True
    try:
        return _argon2_hasher.check_needs_rehash(hashed_password)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> str:
    if not password or len(password) < 10:
        raise ValueError("Password must be at least 10 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if not any(c.islower() for c in password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(c.isupper() for c in password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(c.isdigit() for c in password):
        raise ValueError("Password must include at least one digit.")
    return password


def validate_email_strict(email: str) -> str:
    cleaned = email.strip().lower()
    if len(cleaned) > 255 or not EMAIL_REGEX.match(cleaned):
        raise ValueError("Invalid email format. Please provide a valid email address.")
    return cleaned


def validate_avatar_url(avatar_url: Optional[str]) -> Optional[str]:
    if avatar_url is None or avatar_url == "":
        return None
    val = avatar_url.strip()
    if val.startswith("data:"):
        if len(val) > MAX_AVATAR_BYTES:
            raise ValueError("Avatar image exceeds maximum allowed size (512 KB).")
        if not _DATA_IMAGE_RE.match(val):
            raise ValueError("Avatar data URL must be a valid PNG, JPEG, or WebP base64 image.")
        return val
    if val.startswith("https://") and len(val) <= 2048:
        return val
    raise ValueError("Avatar URL must be an HTTPS URL or a valid PNG/JPEG/WebP base64 data URL.")


# ==========================================
# Opaque & JWT Tokens
# ==========================================

def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID, role: str = "user") -> str:
    now = utcnow()
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.get_effective_jwt_secret(), algorithm=settings.JWT_ALGORITHM)


def create_oauth_state_token(provider: str, state: str, nonce: str, code_verifier: str) -> str:
    now = utcnow()
    expire = now + timedelta(minutes=10)
    payload = {
        "type": "oauth_state",
        "provider": provider,
        "state": state,
        "nonce": nonce,
        "code_verifier": code_verifier,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.get_effective_jwt_secret(), algorithm=settings.JWT_ALGORITHM)


def decode_oauth_state_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        settings.get_effective_jwt_secret(),
        algorithms=[settings.JWT_ALGORITHM],
    )
    if payload.get("type") != "oauth_state":
        raise jwt.InvalidTokenError("Invalid OAuth state token type.")
    return payload


# ==========================================
# Cookie Helpers
# ==========================================

def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    refresh_max_age: int,
) -> None:
    secure = settings.effective_cookie_secure
    samesite = settings.COOKIE_SAMESITE
    domain = settings.COOKIE_DOMAIN or None

    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        domain=domain,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        domain=domain,
        max_age=refresh_max_age,
        path="/auth",
    )
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite=samesite,
        domain=domain,
        max_age=refresh_max_age,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    secure = settings.effective_cookie_secure
    samesite = settings.COOKIE_SAMESITE
    domain = settings.COOKIE_DOMAIN or None

    response.delete_cookie(key="access_token", httponly=True, secure=secure, samesite=samesite, domain=domain, path="/")
    response.delete_cookie(key="refresh_token", httponly=True, secure=secure, samesite=samesite, domain=domain, path="/auth")
    response.delete_cookie(key="csrf_token", httponly=False, secure=secure, samesite=samesite, domain=domain, path="/")


# ==========================================
# CSRF Protection
# ==========================================

def verify_csrf(request: Request) -> None:
    if not settings.CSRF_ENABLED:
        return
    cookie_token = request.cookies.get("csrf_token")
    header_token = request.headers.get("X-CSRF-Token")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


# ==========================================
# Bounded Sliding-Window Rate Limiter & Trusted Proxy IP (EXT-06)
# ==========================================

class BoundedRateLimiter:
    """
    Bounded LRU sliding-window rate limiter with periodic cleanup and Retry-After headers.
    Prevents unbounded memory growth under IP-spoofing or high-cardinality traffic.
    """

    def __init__(self, max_buckets: int = 10_000) -> None:
        self._max_buckets = max(100, max_buckets)
        self._buckets: OrderedDict[str, Deque[float]] = OrderedDict()

    def reset(self) -> None:
        self._buckets.clear()

    def bucket_count(self) -> int:
        return len(self._buckets)

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        now = time.monotonic()
        cutoff = now - window_seconds

        bucket = self._buckets.get(key)
        if bucket is None:
            while len(self._buckets) >= self._max_buckets:
                self._buckets.popitem(last=False)
            bucket = deque()
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(math.ceil(bucket[0] + window_seconds - now)))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait before trying again.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)


rate_limiter = BoundedRateLimiter(max_buckets=settings.RATE_LIMIT_MAX_BUCKETS)


def client_ip(request: Request) -> str:
    """
    Extract client IP safely. Only trusts X-Forwarded-For when the direct peer is
    a configured trusted proxy (or TRUST_ALL_PROXIES=true behind Railway edge).
    """
    peer_ip = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and (settings.TRUST_ALL_PROXIES or peer_ip in settings.trusted_proxy_ips_set):
        # Take the left-most client IP from trusted proxy chain
        candidate = forwarded.split(",")[0].strip()
        if candidate:
            return candidate[:64]
    return peer_ip[:64]


# ==========================================
# Server-Side Google reCAPTCHA v3 Verification (EXT-02)
# ==========================================

async def verify_recaptcha_token(
    token: Optional[str],
    expected_action: Optional[str] = None,
    remote_ip: Optional[str] = None,
) -> bool:
    """
    Verify Google reCAPTCHA v3 token server-side:
    - Never accepts hardcoded dev bypass strings.
    - Checks success, minimum score, expected action, allowed hostname, and challenge_ts freshness.
    """
    if not settings.RECAPTCHA_ENABLED:
        return True
    if not settings.RECAPTCHA_SECRET_KEY:
        logger.error("RECAPTCHA_ENABLED is true but RECAPTCHA_SECRET_KEY is not configured.")
        return False
    if not token or not token.strip():
        return False

    payload = {
        "secret": settings.RECAPTCHA_SECRET_KEY,
        "response": token.strip(),
    }
    if remote_ip:
        payload["remoteip"] = remote_ip

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(settings.RECAPTCHA_VERIFY_URL, data=payload)
            resp.raise_for_status()
            data = resp.json()

        if not isinstance(data, dict) or data.get("success") is not True:
            return False

        # CP4-03: Mandatory reCAPTCHA v3 fields — reject malformed responses missing score/action/hostname/challenge_ts
        raw_score = data.get("score")
        if raw_score is None:
            logger.warning("reCAPTCHA v3 response missing mandatory 'score' field.")
            return False
        try:
            score = float(raw_score)
        except (TypeError, ValueError):
            return False
        if score < settings.RECAPTCHA_MIN_SCORE:
            logger.warning("reCAPTCHA rejected due to low score: %s", score)
            return False

        if expected_action:
            returned_action = data.get("action")
            if not returned_action or returned_action != expected_action:
                logger.warning("reCAPTCHA action mismatch or missing: expected=%s got=%s", expected_action, returned_action)
                return False

        hostname = (data.get("hostname") or "").strip().lower()
        allowed_hosts = settings.recaptcha_allowed_hostnames_list
        if not hostname:
            logger.warning("reCAPTCHA v3 response missing mandatory 'hostname' field.")
            return False
        if allowed_hosts and hostname not in allowed_hosts:
            logger.warning("reCAPTCHA hostname mismatch: %s not in %s", hostname, allowed_hosts)
            return False

        challenge_ts = data.get("challenge_ts")
        if not challenge_ts:
            logger.warning("reCAPTCHA v3 response missing mandatory 'challenge_ts' field.")
            return False
        try:
            ts_dt = datetime.fromisoformat(str(challenge_ts).replace("Z", "+00:00"))
            age_seconds = (utcnow() - ts_dt).total_seconds()
            if age_seconds > settings.RECAPTCHA_MAX_AGE_SECONDS or age_seconds < -30:
                logger.warning("reCAPTCHA token failed freshness check (age=%.1fs)", age_seconds)
                return False
        except ValueError:
            return False

        return True
    except Exception as exc:
        logger.error("reCAPTCHA verification error: %s", exc)
        return False


# ==========================================
# Session Cleanup Helper (EXT-04)
# ==========================================

async def cleanup_expired_auth_records(db: AsyncSession, retention_days: int = 7) -> dict:
    """Purge expired/revoked sessions and expired/used auth tokens older than retention window."""
    cutoff = utcnow() - timedelta(days=retention_days)
    sess_res = await db.execute(
        delete(UserSession).where(
            or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff)
        )
    )
    tok_res = await db.execute(
        delete(AuthToken).where(
            or_(AuthToken.expires_at < cutoff, AuthToken.used_at < cutoff)
        )
    )
    await db.commit()
    return {
        "sessions_deleted": int(sess_res.rowcount or 0),
        "tokens_deleted": int(tok_res.rowcount or 0),
    }


# ==========================================
# FastAPI Auth Dependencies
# ==========================================

def is_session_idle_expired(session: UserSession, now: datetime) -> bool:
    last_act = session.last_activity_at or session.created_at
    if last_act.tzinfo is None:
        last_act = last_act.replace(tzinfo=timezone.utc)
    return (now - last_act) > timedelta(minutes=settings.SESSION_IDLE_TIMEOUT_MINUTES)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    if token.startswith("Bearer "):
        token = token[len("Bearer "):]

    try:
        payload = jwt.decode(
            token,
            settings.get_effective_jwt_secret(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please refresh or sign in again.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type.")

    try:
        user_id = uuid.UUID(str(payload.get("sub")))
        session_id = uuid.UUID(str(payload.get("sid")))
    except (ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token claims.")

    now = utcnow()
    session_result = await db.execute(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.family_expires_at > now,
        )
    )
    active_session = session_result.scalar_one_or_none()
    if not active_session or is_session_idle_expired(active_session, now):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer active.",
        )

    # CP4-01: Update idle activity timestamp (throttled to 60s to avoid write amplification)
    last_act = active_session.last_activity_at or active_session.created_at
    if last_act.tzinfo is None:
        last_act = last_act.replace(tzinfo=timezone.utc)
    if (now - last_act) >= timedelta(seconds=60):
        active_session.last_activity_at = now
        await db.commit()

    user_result = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not active.")

    return user


async def get_current_user_id(user: User = Depends(get_current_user)) -> uuid.UUID:
    return user.id


async def require_admin_or_ingest_service(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> str:
    provided_key = request.headers.get("X-Internal-API-Key", "")
    configured_key = settings.INTERNAL_INGEST_API_KEY
    if configured_key and provided_key and hmac.compare_digest(provided_key, configured_key):
        return "service:internal-ingest"

    user = await get_current_user(request, db)
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or ingestion service authorization required.",
        )
    return f"admin:{user.id}"
