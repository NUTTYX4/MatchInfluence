import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import (
    clear_auth_cookies,
    client_ip,
    create_access_token,
    create_oauth_state_token,
    decode_oauth_state_token,
    generate_opaque_token,
    get_current_user,
    get_password_hash_async,
    hash_token,
    is_session_idle_expired,
    password_needs_rehash,
    rate_limiter,
    set_auth_cookies,
    utcnow,
    validate_avatar_url,
    validate_email_strict,
    validate_password_strength,
    verify_csrf,
    verify_password_async,
    verify_recaptcha_token,
)
from app.database import get_db
from app.models.user import AuthToken, OAuthIdentity, User, UserSession
from app.services.email_service import send_password_reset_email, send_verification_email
from app.services.oidc_service import (
    VerifiedOIDCIdentity,
    build_google_authorize_url,
    build_microsoft_authorize_url,
    complete_oidc_exchange,
    generate_pkce_pair,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])


# ==========================================
# Schemas
# ==========================================

class PublicAuthConfigResponse(BaseModel):
    recaptcha_enabled: bool
    recaptcha_site_key: Optional[str] = None
    google_oauth_enabled: bool
    microsoft_oauth_enabled: bool
    require_email_verification: bool


class UserProfileResponse(BaseModel):
    id: str
    email: str
    full_name: str
    company_or_agency: Optional[str] = None
    avatar_url: Optional[str] = None
    is_email_verified: bool
    role: str


class UserRegister(BaseModel):
    email: str
    password: str
    recaptcha_token: Optional[str] = None
    full_name: Optional[str] = Field(default=None, max_length=150)
    company_or_agency: Optional[str] = Field(default=None, max_length=200)
    avatar_url: Optional[str] = None

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return validate_email_strict(v)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)

    @field_validator("avatar_url")
    @classmethod
    def check_avatar(cls, v: Optional[str]) -> Optional[str]:
        return validate_avatar_url(v)


class UserLogin(BaseModel):
    email: str
    password: str
    remember_me: bool = False
    recaptcha_token: Optional[str] = None

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return validate_email_strict(v)


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=150)
    company_or_agency: Optional[str] = Field(default=None, max_length=200)
    avatar_url: Optional[str] = None

    @field_validator("avatar_url")
    @classmethod
    def check_avatar(cls, v: Optional[str]) -> Optional[str]:
        return validate_avatar_url(v)


class ForgotPasswordRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return validate_email_strict(v)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return validate_email_strict(v)


# ==========================================
# Helpers
# ==========================================

def _serialize_profile(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name or user.email.split("@")[0].capitalize(),
        "company_or_agency": user.company_or_agency,
        "avatar_url": user.avatar_url,
        "is_email_verified": bool(user.is_email_verified),
        "role": user.role,
    }


async def _issue_session_cookies(
    db: AsyncSession,
    request: Request,
    response: Response,
    user: User,
    remember_me: bool = False,
    family_id: Optional[uuid.UUID] = None,
    family_expires_at: Optional[datetime] = None,
) -> UserSession:
    now = utcnow()
    ttl_days = settings.REMEMBER_ME_EXPIRE_DAYS if remember_me else settings.REFRESH_TOKEN_EXPIRE_DAYS
    proposed_exp = now + timedelta(days=ttl_days)
    effective_family_exp = family_expires_at or proposed_exp
    expires_at = min(proposed_exp, effective_family_exp)
    remaining_seconds = max(1, int((expires_at - now).total_seconds()))
    raw_refresh = generate_opaque_token(32)
    csrf_token = generate_opaque_token(24)

    session = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        refresh_token_hash=hash_token(raw_refresh),
        is_remember_me=remember_me,
        expires_at=expires_at,
        family_expires_at=effective_family_exp,
        last_activity_at=now,
        user_agent=(request.headers.get("user-agent") or "")[:512] or None,
        ip_address=client_ip(request)[:64],
    )
    db.add(session)
    await db.flush()

    access_token = create_access_token(user.id, session.id, user.role)
    set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        refresh_max_age=remaining_seconds,
    )
    return session


async def _create_auth_token(
    db: AsyncSession,
    user_id: uuid.UUID,
    token_type: str,
    expires_delta: timedelta,
) -> str:
    now = utcnow()
    # Invalidate prior unused tokens of the same type for this user (EXT-07)
    await db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user_id,
            AuthToken.token_type == token_type,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = generate_opaque_token(32)
    token_row = AuthToken(
        id=uuid.uuid4(),
        user_id=user_id,
        token_type=token_type,
        token_hash=hash_token(raw_token),
        expires_at=now + expires_delta,
    )
    db.add(token_row)
    await db.flush()
    return raw_token


async def _resolve_or_create_oidc_user(
    db: AsyncSession,
    identity: VerifiedOIDCIdentity,
) -> tuple[User, Optional[str]]:
    """
    Resolve an OIDC identity safely:
    1. Existing `(provider, provider_subject)` -> direct login.
    2. Matching existing email -> ONLY link when BOTH provider verified the email AND
       `ALLOW_VERIFIED_EMAIL_AUTO_LINK=true` AND local user is verified; otherwise 409 Conflict.
    3. New user -> create user (if email not verified, mark unverified and issue verification token).
    """
    oauth_res = await db.execute(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == identity.provider,
            OAuthIdentity.provider_subject == identity.subject,
        )
    )
    existing_oauth = oauth_res.scalar_one_or_none()
    if existing_oauth:
        user_res = await db.execute(select(User).where(User.id == existing_oauth.user_id, User.is_active.is_(True)))
        user = user_res.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
        if identity.email:
            existing_oauth.email = identity.email
        existing_oauth.email_verified = identity.email_verified
        existing_oauth.provider_tenant_id = identity.tenant_id
        return user, None

    if not identity.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identity provider did not supply an email address.",
        )

    user_res = await db.execute(select(User).where(User.email == identity.email))
    existing_user = user_res.scalar_one_or_none()
    pending_verify_token: Optional[str] = None

    if existing_user:
        if not existing_user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
        if not (settings.ALLOW_VERIFIED_EMAIL_AUTO_LINK and identity.email_verified and existing_user.is_email_verified):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account already exists with this email. Sign in with your existing method to link SSO explicitly.",
            )
        user = existing_user
    else:
        user = User(
            id=uuid.uuid4(),
            email=identity.email,
            hashed_password=await get_password_hash_async(secrets.token_urlsafe(32)),
            full_name=identity.full_name,
            is_email_verified=bool(identity.email_verified),
            email_verified_at=utcnow() if identity.email_verified else None,
            role="user",
            is_active=True,
        )
        db.add(user)
        await db.flush()
        if not identity.email_verified:
            pending_verify_token = await _create_auth_token(
                db,
                user.id,
                token_type="email_verification",
                expires_delta=timedelta(hours=settings.EMAIL_VERIFICATION_EXPIRE_HOURS),
            )

    link = OAuthIdentity(
        id=uuid.uuid4(),
        user_id=user.id,
        provider=identity.provider,
        provider_subject=identity.subject,
        provider_tenant_id=identity.tenant_id,
        email=identity.email,
        email_verified=identity.email_verified,
    )
    db.add(link)
    await db.flush()
    return user, pending_verify_token


# ==========================================
# Public Auth Config Endpoint (EXT-02 / EXT-03)
# ==========================================

@router.get("/config", response_model=PublicAuthConfigResponse)
async def get_public_auth_config():
    return PublicAuthConfigResponse(
        recaptcha_enabled=settings.RECAPTCHA_ENABLED,
        recaptcha_site_key=settings.RECAPTCHA_SITE_KEY if settings.RECAPTCHA_ENABLED else None,
        google_oauth_enabled=settings.GOOGLE_OAUTH_ENABLED and bool(settings.GOOGLE_CLIENT_ID),
        microsoft_oauth_enabled=settings.MICROSOFT_OAUTH_ENABLED and bool(settings.MICROSOFT_CLIENT_ID),
        require_email_verification=settings.REQUIRE_EMAIL_VERIFICATION,
    )


# ==========================================
# Email/Password & Verification Endpoints
# ==========================================

@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    request: Request,
    user_data: UserRegister,
    db: AsyncSession = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"register:{ip}", max_requests=10, window_seconds=300)

    if not await verify_recaptcha_token(user_data.recaptcha_token, expected_action="register", remote_ip=ip):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Security verification (reCAPTCHA) failed.",
        )

    hashed = await get_password_hash_async(user_data.password)
    new_user = User(
        id=uuid.uuid4(),
        email=user_data.email,
        hashed_password=hashed,
        full_name=user_data.full_name or user_data.email.split("@")[0].capitalize(),
        company_or_agency=user_data.company_or_agency,
        avatar_url=user_data.avatar_url,
        is_email_verified=False,
        role="user",
        is_active=True,
    )

    try:
        db.add(new_user)
        await db.flush()
        raw_verify_token = await _create_auth_token(
            db,
            new_user.id,
            token_type="email_verification",
            expires_delta=timedelta(hours=settings.EMAIL_VERIFICATION_EXPIRE_HOURS),
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    delivered = await send_verification_email(new_user.email, raw_verify_token, db=db)

    return {
        "status": "success",
        "message": (
            "Account created. Please check your email to verify your address."
            if delivered
            else "Account created. Verification email delivery is pending; use resend verification if needed."
        ),
        "user_id": str(new_user.id),
        "verification_required": settings.REQUIRE_EMAIL_VERIFICATION,
        "verification_email_dispatched": delivered,
    }


@router.post("/verify-email")
async def verify_email(
    request: Request,
    payload: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"verify-email:{client_ip(request)}", max_requests=15, window_seconds=300)

    token_hash = hash_token(payload.token)
    now = utcnow()
    # Atomic row lock prevents concurrent double-consumption (EXT-04)
    res = await db.execute(
        select(AuthToken)
        .where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "email_verification",
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now,
        )
        .with_for_update()
    )
    token_row = res.scalar_one_or_none()
    if not token_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired email verification token.",
        )

    user_res = await db.execute(select(User).where(User.id == token_row.user_id).with_for_update())
    user = user_res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification token.")

    token_row.used_at = now
    user.is_email_verified = True
    user.email_verified_at = now
    await db.commit()

    return {"status": "success", "message": "Email verified successfully."}


@router.post("/resend-verification")
async def resend_verification(
    request: Request,
    payload: ResendVerificationRequest,
    db: AsyncSession = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"resend-verify:{ip}", max_requests=5, window_seconds=300)
    rate_limiter.check(f"resend-verify-email:{payload.email}", max_requests=3, window_seconds=300)

    res = await db.execute(select(User).where(User.email == payload.email, User.is_active.is_(True)))
    user = res.scalar_one_or_none()
    if user and not user.is_email_verified:
        raw_token = await _create_auth_token(
            db,
            user.id,
            token_type="email_verification",
            expires_delta=timedelta(hours=settings.EMAIL_VERIFICATION_EXPIRE_HOURS),
        )
        await db.commit()
        await send_verification_email(user.email, raw_token, db=db)

    return {
        "status": "success",
        "message": "If an unverified account exists for that email, a verification link has been sent.",
    }


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    auth_data: UserLogin,
    db: AsyncSession = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"login:{ip}", max_requests=15, window_seconds=300)
    rate_limiter.check(f"login-email:{auth_data.email}", max_requests=10, window_seconds=300)

    if not await verify_recaptcha_token(auth_data.recaptcha_token, expected_action="login", remote_ip=ip):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Security verification (reCAPTCHA) failed.",
        )

    result = await db.execute(select(User).where(User.email == auth_data.email))
    user = result.scalar_one_or_none()

    if not user or not user.is_active or not await verify_password_async(auth_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if settings.REQUIRE_EMAIL_VERIFICATION and not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before signing in.",
        )

    if password_needs_rehash(user.hashed_password):
        user.hashed_password = await get_password_hash_async(auth_data.password)

    await _issue_session_cookies(db, request, response, user, remember_me=auth_data.remember_me)
    await db.commit()

    return {
        "status": "success",
        "message": "Logged in successfully.",
        "profile": _serialize_profile(user),
    }


@router.post("/refresh")
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"refresh:{client_ip(request)}", max_requests=30, window_seconds=300)
    verify_csrf(request)

    raw_refresh = request.cookies.get("refresh_token")
    if not raw_refresh:
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token.")

    token_hash = hash_token(raw_refresh)
    now = utcnow()
    # Atomic row lock prevents concurrent rotation race conditions (EXT-04)
    res = await db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_hash).with_for_update()
    )
    session = res.scalar_one_or_none()

    if not session:
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    if session.revoked_at is not None:
        logger.warning("Refresh token reuse detected for session family %s; revoking family.", session.family_id)
        await db.execute(
            update(UserSession)
            .where(UserSession.family_id == session.family_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked due to token reuse. Please sign in again.",
        )

    if session.expires_at <= now or session.family_expires_at <= now or is_session_idle_expired(session, now):
        session.revoked_at = now
        await db.commit()
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session expired.")

    user_res = await db.execute(select(User).where(User.id == session.user_id, User.is_active.is_(True)))
    user = user_res.scalar_one_or_none()
    if not user:
        session.revoked_at = now
        await db.commit()
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account inactive.")

    new_session = await _issue_session_cookies(
        db=db,
        request=request,
        response=response,
        user=user,
        remember_me=session.is_remember_me,
        family_id=session.family_id,
        family_expires_at=session.family_expires_at,
    )
    session.revoked_at = now
    session.replaced_by_session_id = new_session.id
    await db.commit()

    return {
        "status": "success",
        "message": "Session refreshed.",
        "profile": _serialize_profile(user),
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    if request.cookies.get("csrf_token"):
        verify_csrf(request)

    now = utcnow()
    raw_refresh = request.cookies.get("refresh_token")
    if raw_refresh:
        await db.execute(
            update(UserSession)
            .where(UserSession.refresh_token_hash == hash_token(raw_refresh), UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    access_cookie = request.cookies.get("access_token")
    if access_cookie:
        tok = access_cookie[7:] if access_cookie.startswith("Bearer ") else access_cookie
        try:
            payload = jwt.decode(
                tok,
                settings.get_effective_jwt_secret(),
                algorithms=[settings.JWT_ALGORITHM],
                options={"verify_exp": False},
            )
            sid = payload.get("sid")
            if sid:
                await db.execute(
                    update(UserSession)
                    .where(UserSession.id == uuid.UUID(str(sid)), UserSession.revoked_at.is_(None))
                    .values(revoked_at=now)
                )
        except Exception:
            pass

    await db.commit()
    clear_auth_cookies(response)
    return {"status": "success", "message": "Logged out successfully."}


@router.post("/forgot-password")
async def forgot_password(
    request: Request,
    req: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"forgot:{ip}", max_requests=5, window_seconds=300)
    rate_limiter.check(f"forgot-email:{req.email}", max_requests=3, window_seconds=300)

    result = await db.execute(select(User).where(User.email == req.email, User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if user:
        raw_token = await _create_auth_token(
            db,
            user.id,
            token_type="password_reset",
            expires_delta=timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
        )
        await db.commit()
        await send_password_reset_email(user.email, raw_token, db=db)

    return {
        "status": "success",
        "message": "If an active account exists with that email address, password recovery instructions have been sent.",
    }


@router.post("/reset-password")
async def reset_password(
    request: Request,
    req: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"reset:{client_ip(request)}", max_requests=10, window_seconds=300)

    now = utcnow()
    token_hash = hash_token(req.token)
    # Atomic row lock guarantees single-use under concurrent reset attempts (EXT-04)
    res = await db.execute(
        select(AuthToken)
        .where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "password_reset",
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now,
        )
        .with_for_update()
    )
    token_row = res.scalar_one_or_none()
    if not token_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password recovery token.",
        )

    user_res = await db.execute(
        select(User).where(User.id == token_row.user_id, User.is_active.is_(True)).with_for_update()
    )
    user = user_res.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password recovery token.",
        )

    token_row.used_at = now
    user.hashed_password = await get_password_hash_async(req.new_password)

    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()

    return {
        "status": "success",
        "message": "Password updated successfully. Please sign in with your new password.",
    }


# ==========================================
# Profile Endpoints
# ==========================================

@router.get("/me", response_model=UserProfileResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return _serialize_profile(current_user)


@router.put("/me", response_model=UserProfileResponse)
async def update_me(
    request: Request,
    profile_data: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    verify_csrf(request)

    if profile_data.full_name is not None:
        current_user.full_name = profile_data.full_name.strip() or current_user.full_name
    if profile_data.company_or_agency is not None:
        current_user.company_or_agency = profile_data.company_or_agency.strip() or None
    if profile_data.avatar_url is not None:
        current_user.avatar_url = profile_data.avatar_url

    await db.commit()
    await db.refresh(current_user)
    return _serialize_profile(current_user)


# ==========================================
# OIDC Authorization Code + PKCE Flows (Google & Microsoft)
# ==========================================

def _start_oidc_flow(provider: str) -> RedirectResponse:
    state = generate_opaque_token(24)
    nonce = generate_opaque_token(24)
    code_verifier, code_challenge = generate_pkce_pair()

    try:
        if provider == "google":
            authorize_url = build_google_authorize_url(state, nonce, code_challenge)
        elif provider == "microsoft":
            authorize_url = build_microsoft_authorize_url(state, nonce, code_challenge)
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported provider.")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))

    state_jwt = create_oauth_state_token(provider, state, nonce, code_verifier)
    redirect = RedirectResponse(url=authorize_url, status_code=status.HTTP_302_FOUND)
    redirect.set_cookie(
        key="oauth_state",
        value=state_jwt,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        max_age=600,
        path="/auth/oauth",
    )
    return redirect


async def _handle_oidc_callback(
    provider: str,
    request: Request,
    code: Optional[str],
    state: Optional[str],
    error: Optional[str],
    db: AsyncSession,
) -> RedirectResponse:
    if error:
        # Handle user cancellation or provider error safely without leaking raw error text
        code_tag = "oauth_cancelled" if error == "access_denied" else "oauth_provider_error"
        redirect = RedirectResponse(
            url=f"{settings.FRONTEND_URL.rstrip('/')}/?auth_error={code_tag}",
            status_code=status.HTTP_302_FOUND,
        )
        redirect.delete_cookie(key="oauth_state", path="/auth/oauth")
        return redirect

    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing OAuth code or state.")

    state_cookie = request.cookies.get("oauth_state")
    if not state_cookie:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing OAuth state cookie.")

    try:
        state_data = decode_oauth_state_token(state_cookie)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state.")

    if state_data.get("provider") != provider or state_data.get("state") != state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OAuth state mismatch.")

    try:
        identity = await complete_oidc_exchange(
            provider=provider,
            code=code,
            code_verifier=state_data["code_verifier"],
            expected_nonce=state_data["nonce"],
        )
    except Exception as exc:
        logger.warning("%s OIDC verification failed: %s", provider, exc)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"{provider.capitalize()} identity verification failed.")

    user, pending_verify_token = await _resolve_or_create_oidc_user(db, identity)
    if pending_verify_token:
        await db.commit()
        await send_verification_email(user.email, pending_verify_token, db=db)

    if settings.REQUIRE_EMAIL_VERIFICATION and not user.is_email_verified:
        redirect = RedirectResponse(
            url=f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?pending=1",
            status_code=status.HTTP_302_FOUND,
        )
        redirect.delete_cookie(key="oauth_state", path="/auth/oauth")
        return redirect

    redirect = RedirectResponse(url=f"{settings.FRONTEND_URL.rstrip('/')}/", status_code=status.HTTP_302_FOUND)
    redirect.delete_cookie(key="oauth_state", path="/auth/oauth")
    await _issue_session_cookies(db, request, redirect, user, remember_me=False)
    await db.commit()
    return redirect


@router.get("/oauth/google/start")
async def google_oauth_start():
    return _start_oidc_flow("google")


@router.get("/oauth/google/callback")
async def google_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_oidc_callback("google", request, code, state, error, db)


@router.get("/oauth/microsoft/start")
async def microsoft_oauth_start():
    return _start_oidc_flow("microsoft")


@router.get("/oauth/microsoft/callback")
async def microsoft_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_oidc_callback("microsoft", request, code, state, error, db)
