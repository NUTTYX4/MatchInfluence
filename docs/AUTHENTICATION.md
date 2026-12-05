# MatchInfluence V3 — Authentication & Session Design

## Planned Production Controls (Phase 3)

- **Password Hashing:** Argon2id (`argon2-cffi`) with legacy bcrypt verification and automatic transparent rehash on login.
- **Password Policy:** Consistent server-side enforcement (minimum 10 characters, complexity checks, max length cap without silent truncation).
- **Tokens & TTLs (Configurable):**
  - Access JWT: `15 minutes` (HTTP-only cookie `access_token`)
  - Refresh Session: `7 days` (`30 days` with `remember_me=true`), HTTP-only cookie `refresh_token`, stored hashed in `user_sessions`
  - Password Recovery Token: `15 minutes`, random 32-byte URL-safe token, SHA-256 hashed in `auth_tokens`, single-use
  - Email Verification Token: `24 hours`, random 32-byte URL-safe token, SHA-256 hashed in `auth_tokens`, single-use
- **Session Rotation & Revocation:** Every refresh rotates the refresh token within a `family_id`. Reuse of an already-rotated token immediately revokes the entire session family. Logout and password reset revoke active sessions.
- **CSRF & Cookies:** Double-submit CSRF cookie (`csrf_token`) + `X-CSRF-Token` header on state-changing authenticated endpoints; `HttpOnly`, `Secure` (in production), `SameSite=Lax` (or `None` when cross-site explicitly configured).
- **SSO:** Google OIDC (authorization code + PKCE + state + nonce) and Microsoft Entra ID OIDC (configurable tenant, authorization code + PKCE + state + nonce). Apple SSO removed completely.
- **Bot Protection & Rate Limiting:** Real server-side Google reCAPTCHA verification (with explicit test/dev override disabled in production) + in-process sliding-window rate limiting on auth endpoints.
