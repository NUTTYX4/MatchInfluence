# MatchInfluence V3 — Production Audit Report

> **Audit Date:** 2026-12-06  
> **Baseline Branch & Commit:** `main` @ `b2c605deceb86490a0eda91fc9634c3a39da0779`  
> **Target Hardening Branch:** `production/backend-hardening`  
> **Auditor:** Antigravity (Implementation Agent — Initial Baseline Audit)

---

## 1. Branch & Repository State Verification

- Verified `origin/main` at `b2c605deceb86490a0eda91fc9634c3a39da0779`.
- Inspected `origin/backend/ready` (2 commits ahead, 20 behind `main`):
  - `e2cddf4`: deleted `repomix-output.xml` (already deleted on `main`).
  - `67cb78c`: older UI rebuild checkpoint (`2026-08-04`) superseded by `main`.
- All other remote branches (`debug/engine-hardening`, `demo-v3-stable`, `feature/*`) are `0` commits ahead of `main`.
- No `.github/workflows/` CI configuration exists.
- **Decision:** Use `main` (`b2c605d`) as the baseline for `production/backend-hardening`.

---

## 2. Redacted Secret Scan Findings (Git History & Tracked Files)

> **Security Notice:** No secret values are reproduced here. All previously committed credentials MUST be considered compromised and rotated by their owner.

| Finding | Severity | Affected Historical Commits / Files | Required Action |
| :--- | :---: | :--- | :--- |
| GitHub PAT (`github_pat_*`) in git history | **CRITICAL** | `1f6cc51`, `30fe3bd`, `e2cddf4`, `67cb78c`, `49875dc`, `8f39f5c` (`.env.example`, `repomix-output.*`, `README*.md`) | Rotate GitHub PAT immediately; do not rewrite history without explicit user approval |
| Google API Key (`AIza*`) in git history | **CRITICAL** | `e293f63`, `1f6cc51` (`.env.example`) | Rotate Google/YouTube/Gemini API keys immediately |
| Apify Token (`apify_api_*`) in git history | **CRITICAL** | `e293f63`, `1f6cc51`, `67cb78c`, `49875dc`, `8f39f5c` (`.env.example`, `frontend-ui/src/pages/Settings.tsx`) | Rotate Apify token immediately |
| Plaintext test account credentials in `README.md` | **HIGH** | `README.md` lines 152–154 | Remove personal/hardcoded test credentials from documentation |
| Hardcoded fallback JWT secret in code | **CRITICAL** | `app/core/security.py:10` (`"your-super-secret-dev-key"`) | Require `JWT_SECRET_KEY` via validated config; fail fast in production |

---

## 3. Codebase Security, Reliability & Architecture Findings

### CRITICAL

1. **Unauthenticated Account Takeover via Password Reset (`app/routers/auth.py:283-311`)** `[AUTH-01]`
   - `POST /auth/forgot-password` returns a hardcoded token (`REC-MI-9921-X5` / `REC-MI-DEV-GUEST`) in the HTTP response and logs it, leaking account existence.
   - `POST /auth/reset-password` accepts ANY token with `len >= 5` without server-side validation, allowing anyone to reset any user's password, and returns 404 for unknown emails (enumeration).
2. **Complete reCAPTCHA Bypass (`app/routers/auth.py:78-83`, `frontend-ui/src/api/client.ts:48,54`)** `[AUTH-02]`
   - `verify_recaptcha()` returns `True` for `None`, `"dev_bypass"`, `"verified_client_session"`, or any non-empty string.
3. **SSO Production Bypass & Hardcoded Identity (`app/routers/auth.py:152-205`, `frontend-ui/src/pages/Authentication.tsx:48,437-455`)** `[AUTH-03]` `[AUTH-04]`
   - Google SSO has a `dev_` bypass to a hardcoded personal email and expects an ID token while frontend `useGoogleLogin` sends an `access_token` (token-type mismatch). No `email_verified` or stable provider `sub` check; blindly auto-links by email.
   - Apple SSO has a `dev_` bypass in production and simulated frontend login (`react-apple-signin-auth` unused/placeholder). Must be removed and replaced with Microsoft Entra ID OIDC.
4. **Overly Permissive CORS with Credentials (`app/main.py:63-70`)** `[AUTH-05]`
   - `allow_origin_regex=r"https://.*\.vercel\.app"` with `allow_credentials=True` allows ANY third-party Vercel site to make credentialed cross-origin requests.
5. **Unauthenticated Paid-API Ingestion Endpoint (`app/main.py:190-203`)** `[AUTH-06]`
   - `POST /influencers/ingest` has NO authentication or authorization. Any unauthenticated caller can trigger paid Apify/YouTube/LLM scraping.
   - `GET /influencers` also lacks authentication and pagination.

### HIGH

6. **Weak Session & Password Security (`app/core/security.py`, `app/routers/auth.py`)** `[AUTH-01]` `[AUTH-02]`
   - 7-day static JWT access cookie; no server-side session persistence, no refresh-token rotation or reuse detection, no logout/password-change revocation, no CSRF protection, no rate limiting, no email verification.
   - `/auth/register` lacks password strength validation; bcrypt truncates at 72 bytes (`[:72]`); Argon2id not used.
   - `rememberMe` UI checkbox is completely unwired.
   - `avatar_url` accepts arbitrary unbounded strings (potential `javascript:` XSS / payload bloat).
7. **Broken Frontend Auth Lifecycle (`frontend-ui/src/App.tsx`, `client.ts`)** `[AUTH-07]`
   - No `/auth/me` session restoration on mount; falls back to fake `"Guest User"` profile on error; logout does not call `/auth/logout`; no token-refresh mutex.
8. **Inverted Environment Variable Precedence & Unsafe DB Config (`app/config.py:34-43`, `app/database.py:10-13`)** `[DB-01]`
   - `settings_customise_sources` puts `dotenv_settings` before `env_settings` (overrides container/production env vars!).
   - `create_async_engine(..., echo=True)` leaks raw SQL in production logs; no `pool_pre_ping` or SSL configuration; ChromaDB initialized eagerly at import time.
   - `alembic/env.py` calls `ensure_database_exists` unconditionally even in managed production Postgres.
9. **Database Schema & Postgres-to-Chroma Synchronization Bugs (`app/models/influencer.py`, `app/services/data_service.py`, `app/services/data_scraper/scraper.py`)** `[DB-02]` `[DB-03]`
   - `Influencer.username` is globally unique instead of platform-scoped (`(platform, platform_user_id)` / `(platform, username)`).
   - Refresh overwrites `price_per_post` with `None` when scraper lacks pricing.
   - Dual-write to Postgres then ChromaDB has no outbox, reconciliation, or rebuild mechanism.
   - Scraper falls back to a **zero vector** (`[0.0] * 384`) on embedding failure, corrupting cosine search.
   - `Influencer.id` passed as `str` instead of `uuid.UUID`.
10. **Broken Matching Mathematics & Scoring (`app/services/matching.py`, `app/services/scoring.py`, `app/services/llm.py`)** `[AI-01]` `[AI-02]` `[AI-03]`
    - `budget` and `target_reach` are never evaluated during matching.
    - Missing `price_per_post` yields `cpe = 0.0` (treated as free!).
    - Engagement rate units mismatch (`0.03` fraction in `data_service.py` vs `3.0` percentage in `scoring.py`).
    - YouTube profiles lack likes/comments, yielding `0` ER/CLR and unfair bot penalties.
    - Sequential LLM calls with `asyncio.sleep(1)` per candidate; no bounded concurrency or timeouts on all calls.
    - No `match_run_id` or idempotency; repeated `/match` calls duplicate rows and skew `/campaigns/{id}/analytics`.
    - `/campaigns/generate` silently invents defaults (`budget=1000.0`, `target_reach=10000`) and persists without user confirmation.
    - `AIEngine` loads `SentenceTransformer` eagerly at import time.
    - Frontend claims unsupported `95%` matching accuracy (`Authentication.tsx:179`).
11. **Unbounded Background Crawler (`scripts/scraper_crawler.py`, `scripts/scraper_circuit_breaker.py`, `scripts/run_weekly_scraper.py`)** `[JOB-01]`
    - Runs `while True:` indefinitely with no max profiles, no daily/monthly spending caps, no overlap lock, no job history table, no auth header for ingestion, and does not refresh stale existing creators first.
12. **Missing Production Packaging, Health Checks & Automated Tests (`app/main.py`, `requirements.txt`, `test_api.py`)** `[DEP-01]` `[TEST-01]`
    - Unpinned `requirements.txt`; no `Dockerfile`, `docker-compose.yml`, Railway config, or GitHub Actions CI.
    - Artificial `keep_alive_loop()` pinging localhost every 14 minutes using deprecated `@app.on_event("startup")`.
    - No `/health/live` or `/health/ready` probes; no security headers middleware; no automated test suite (`test_api.py` is a manual script).
