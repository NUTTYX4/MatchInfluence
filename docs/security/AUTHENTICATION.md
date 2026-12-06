# MatchInfluence V3 — Authentication & Session Design

## Implemented Production Controls (Phases 3 & CP-03 Remediation)

- **Password Hashing:** Argon2id (`argon2-cffi`) with concurrency-bounded async execution (`PASSWORD_HASH_MAX_CONCURRENCY=4`), legacy bcrypt verification, and automatic transparent Argon2id rehash on login.
- **Password Policy:** Consistent server-side enforcement (10–128 chars, uppercase, lowercase, digit) on registration and password reset.
- **Tokens & Lifetimes (Configurable):**
  - Access JWT: `15 minutes` (HTTP-only cookie `access_token`, verified against active `user_sessions` row; updates `last_activity_at` throttled every 60s).
  - Refresh Session: `7 days` absolute family lifetime (`30 days` with `remember_me=true`) enforced via immutable `user_sessions.family_expires_at` across all rotations + **`24 hours` idle timeout** (`SESSION_IDLE_TIMEOUT_MINUTES=1440`, tracked via `user_sessions.last_activity_at`).
  - Password Recovery Token: `15 minutes`, random 32-byte URL-safe token, SHA-256 hashed in `auth_tokens`, single-use.
  - Email Verification Token: `24 hours`, random 32-byte URL-safe token, SHA-256 hashed in `auth_tokens`, single-use.
  - Issuing a new verification or recovery token automatically invalidates prior unused tokens of the same type for that user.
- **Atomic Concurrency Controls (`EXT-04`):**
  - `POST /auth/refresh`, `POST /auth/reset-password`, and `POST /auth/verify-email` use PostgreSQL `SELECT ... FOR UPDATE` row locks so simultaneous requests serialize cleanly: refresh rotation detects reuse and revokes the entire `family_id`, and single-use tokens can never be double-consumed.
- **Google reCAPTCHA v3 (`EXT-02`):**
  - Frontend dynamically fetches `GET /auth/config`, loads Google reCAPTCHA v3 (`api.js?render=<site_key>`), and acquires a fresh action-scoped token (`login` / `register`) before each submission (auto-renewing after expiration or errors).
  - Backend validates `success`, `score >= RECAPTCHA_MIN_SCORE`, `action`, `hostname`, and `challenge_ts` freshness (`<= 120s`). No production bypasses exist.
- **Google & Microsoft Entra ID OIDC (`EXT-05`):**
  - Explicit opt-in (`GOOGLE_OAUTH_ENABLED`, `MICROSOFT_OAUTH_ENABLED`); disabled providers return `503` and are hidden in UI.
  - Authorization Code + PKCE (`S256`) + signed `state` + `nonce` + cached RS256 JWKS verification (`lifespan=3600s, timeout=10s`).
  - Microsoft identities are tenant-scoped (`{tid}:{oid}`); `preferred_username` is **never** automatically trusted as verified email.
  - Existing local accounts are **not** silently linked (`ALLOW_VERIFIED_EMAIL_AUTO_LINK=false` by default -> `409 Conflict`). Authenticated self-service OAuth account linking is intentionally **deferred/unsupported in v3.1** and documented clearly so no silent account takeover path exists.
  - Legacy non-tenant-scoped Microsoft `oauth_identities` rows are automatically migrated to `{tid}:{subject}` in Alembic revision `b2c3d4e5f6a7`.
  - Apple SSO and `react-apple-signin-auth` are completely removed.
- **CSRF, Rate Limiting & Proxy Security (`EXT-06`):**
  - Double-submit CSRF cookie (`csrf_token`) + `X-CSRF-Token` header on state-changing authenticated endpoints.
  - Bounded LRU sliding-window rate limiter (`max_buckets=10,000`) with `Retry-After` headers, trusted proxy IP extraction, 1 MB request-size limit, and per-user + global limits on AI endpoints.
- **Transactional Email (`EXT-07`):**
  - Strict TLS SMTP (`ssl.create_default_context()`), bounded retries, persistent `email_outbox` delivery tracking, generic anti-enumeration responses, and functional Resend Verification UI.
