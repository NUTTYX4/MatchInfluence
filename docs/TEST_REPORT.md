# MatchInfluence V3 — Test Report

> **Policy:** Only executed test runs are recorded here. Unexecuted tests are never marked as passed. External-provider live smoke tests requiring unavailable company credentials are explicitly marked `BLOCKED`.

---

## Execution Log

### Run 001 — Toolkit & Audit Verification (2026-12-06)
- **Tested Revision:** `b2c605deceb86490a0eda91fc9634c3a39da0779` (+ `.agents/skills/` and `docs/`)
- **Environment:** Windows 11, Git 2.55.0, Node v24.17.0, Python 3.11.9
- **Results:** Passed: `28` skills validated | Failed: `0` | Skipped: `0`

### Run 002 — Full Backend Hardening, Migration, Frontend Build & Live Health Verification (2026-12-06)
- **Tested Revision:** Working tree for `CP-02` on `production/backend-hardening` (based on `8a42bbb`)
- **Environment:** Windows 11, Python 3.11.9 (`.venv`), local PostgreSQL 16 (`matchinfluence_test_ci` isolated test DB), temporary ChromaDB per test, Node v24.17.0
- **Executed Commands & Outcomes:**
  1. `.\.venv\Scripts\python.exe -m pytest -v`
     - **Passed:** `14` | **Failed:** `0` | **Skipped:** `0` | **Duration:** `12.24s`
     - **Evidence:** `docs/evidence/pytest_backend_run.txt`
     - **Coverage:** Registration, password policy, Argon2id + legacy bcrypt upgrade, email verification (valid/reuse), login, remember-me, logout session revocation, refresh rotation & reuse family revocation, generic password recovery + expiry + reuse + session revocation, server-side reCAPTCHA (rejects `dev_bypass`), rate limiting (429), CSRF (403), security headers, Google OIDC (RS256/nonce/state/PKCE), Microsoft Entra ID OIDC (RS256/tenant/nonce), unauthorized & cross-user isolation, protected `/influencers/ingest`, config env precedence & prod startup fail-fast, embedding validation (rejects zero/NaN/wrong-dim), platform-scoped creator identities, price preservation on refresh, Postgres-to-Chroma outbox failure + reconcile + rebuild, scoring math (budget/reach/missing price/missing YouTube engagement/cosine), empty DB matching, match idempotency, deduplicated analytics, `/campaigns/generate` confirmation guard (422), bounded batch ingestion (disabled by default, stale-first, max-profiles cap), `/health/live`, `/health/ready`.
  2. `alembic downgrade b6ea8ede11c7` && `alembic upgrade head` (against `matchinfluence_test_ci`)
     - **Result:** **PASSED** (`exit code 0`) — verified both fresh-schema upgrade and existing-schema upgrade/downgrade from `b6ea8ede11c7` to `9f4c2a1b8e30`.
  3. `cd frontend-ui && npm run lint` (`oxlint`)
     - **Result:** **PASSED** — `0 warnings, 0 errors` (`10ms`).
  4. `cd frontend-ui && npm run build` (`tsc -b && vite build`)
     - **Result:** **PASSED** (`261ms`, `dist/index.html` + assets generated).
  5. Live Uvicorn Startup & Health/SPA Benchmark (`uvicorn app.main:app --host 127.0.0.1 --port 8765`)
     - **Result:** **PASSED** — Startup `2.49s`, `/health/live` `200` (`7ms`), `/health/ready` `200` (`796ms`, Postgres `ok`, ChromaDB `ok`), SPA `/` `200`.
  6. `docker build`
     - **Result:** **SKIPPED / BLOCKED LOCALLY** — Docker Desktop daemon (`dockerDesktopLinuxEngine`) is not running on the host machine. Must be verified once Docker Desktop is started or via GitHub Actions CI.

---

## External Provider Live Verification Matrix (Company Credentials Required)

| Integration | Automated Local Mocked Test | Live Production Smoke Test | Reason |
| :--- | :---: | :---: | :--- |
| Google OIDC | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company Google OAuth credentials |
| Microsoft Entra ID OIDC | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company Entra ID app registration |
| Transactional Email (SMTP) | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company SMTP & verified sender domain |
| Google reCAPTCHA | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company reCAPTCHA site/secret keys |
| LLM Provider / Gemini | **PASSED** (resilience/fallback) | `BLOCKED` | Requires company-approved API keys & budget |
| YouTube Data API / Apify | **PASSED** (bounded job caps) | `BLOCKED` | Requires company-approved API keys & spending limits |
