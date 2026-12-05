import hashlib
import hmac
import logging
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Optional

import bcrypt
import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User, UserSession

logger = logging.getLogger(__name__)

_argon2_hasher = PasswordHasher()

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+$")
MAX_AVATAR_BYTES = 512 * 1024  # 512 KB base64 payload limit


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ==========================================
# Password Hashing (Argon2id + Legacy bcrypt)
# ==========================================

def get_password_hash(password: str) -> str:
    """Hash a password using Argon2id."""
    return _argon2_hasher.hash(password)


def is_legacy_bcrypt_hash(hashed_password: str) -> bool:
    return hashed_password.startswith(("$2a$", "$2b$", "$2y$"))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against Argon2id or legacy bcrypt hash."""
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


def password_needs_rehash(hashed_password: str) -> bool:
    if is_legacy_bcrypt_hash(hashed_password):
        return True
    try:
        return _argon2_hasher.check_needs_rehash(hashed_password)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> str:
    """Consistent server-side password policy."""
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
    # Readable by JS for double-submit CSRF header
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
# Sliding-Window Rate Limiter
# ==========================================

class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._buckets.clear()

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        now = time.monotonic()
        bucket = self._buckets[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait before trying again.",
            )
        bucket.append(now)


rate_limiter = InMemoryRateLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ==========================================
# Server-Side reCAPTCHA Verification
# ==========================================

async def verify_recaptcha_token(token: Optional[str], remote_ip: Optional[str] = None) -> bool:
    """
    Verify Google reCAPTCHA token server-side.
    Never accepts hardcoded dev bypass strings.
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
        if not data.get("success", False):
            return False
        score = data.get("score")
        if score is not None and float(score) < settings.RECAPTCHA_MIN_SCORE:
            return False
        return True
    except Exception as exc:
        logger.error("reCAPTCHA verification error: %s", exc)
        return False


# ==========================================
# FastAPI Auth Dependencies
# ==========================================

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
        )
    )
    active_session = session_result.scalar_one_or_none()
    if not active_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer active.",
        )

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
    """
    Authorize internal ingestion endpoints via dedicated X-Internal-API-Key OR an authenticated admin user.
    """
    provided_key = request.headers.get("X-Internal-API-Key", "")
    configured_key = settings.INTERNAL_INGEST_API_KEY
    if configured_key and provided_key and hmac.compare_digest(provided_key, configured_key):
        return "service:internal-ingest"

    # Fall back to authenticated admin user
    user = await get_current_user(request, db)
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or ingestion service authorization required.",
        )
    return f"admin:{user.id}"
