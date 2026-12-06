# MatchInfluence V3 — External Review Queue (ChatGPT)

> Dedicated review queue for ChatGPT. No secrets, tokens, or sensitive user data are ever included here.

---

## Checkpoint 01 — Baseline Audit & Persistent Continuity Setup

- **Checkpoint Name:** `CP-01: Baseline Audit & Continuity Setup`
- **Base Revision:** `b2c605deceb86490a0eda91fc9634c3a39da0779` (`main`)
- **Head Revision:** `8a42bbbec69fb57f02249f8630d6413dfcfbb436`
- **Task IDs:** `INIT-01`, `INIT-02`
- **Review Status:** `SUPERSEDED_BY_CP_02`

---

## Checkpoint 02 — Backend Hardening Complete (Backend Approval Gate)

- **Checkpoint Name:** `CP-02: Backend Hardening, DB/Vector Reliability, AI Matching, Jobs, Deployment & Testing`
- **Base Revision:** `b2c605deceb86490a0eda91fc9634c3a39da0779` (`main`)
- **Head Revision:** Latest commit on `production/backend-hardening` (see GitHub compare link)
- **Task IDs:** `DB-01`, `DB-02`, `DB-03`, `AUTH-01`, `AUTH-02`, `AUTH-03`, `AUTH-04`, `AUTH-05`, `AUTH-06`, `AI-01`, `AI-02`, `AI-03`, `JOB-01`, `DEP-01`, `DEP-02`, `TEST-01`, `REV-01`
- **Changed Files:** `app/*`, `alembic/env.py`, `alembic/versions/9f4c2a1b8e30_production_hardening_schema.py`, `scripts/*`, `frontend-ui/package.json`, `frontend-ui/src/{App.tsx,main.tsx,api/client.ts,pages/{Authentication,Analytics,Creators}.tsx}`, `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `railway.toml`, `vercel.json`, `requirements.txt`, `.env.example`, `.github/workflows/ci.yml`, `pytest.ini`, `tests/*`, `README.md`, `docs/*`
- **Summary of Modifications:**
  - Complete Phase 3 auth & security overhaul (Argon2id + bcrypt upgrade, hashed single-use recovery/verification tokens, server-side session rotation & reuse family revocation, CSRF, rate limiting, strict CORS, security headers, real reCAPTCHA, Google & Microsoft Entra ID OIDC, Apple SSO removed, resource ownership & protected ingestion).
  - Complete Phase 4 DB & ChromaDB reliability (env precedence, prod fail-fast, SSL/pooling, Alembic migration `9f4c2a1b8e30`, platform-scoped creator identities, price preservation, zero-vector rejection, `vector_sync_outbox` + reconcile/rebuild).
  - Complete Phase 5 AI matching & scoring correctness (budget/reach evaluation, explicit missing pricing & YouTube engagement, `MatchRun` idempotency, deduplicated analytics, bounded-concurrency hardened LLM, confirmation guard on `/campaigns/generate`).
  - Complete Phase 6 bounded batch ingestion (disabled by default, Postgres advisory lock, stale-first, daily/monthly caps, job history).
  - Complete Phase 7 deployment packaging (`Dockerfile`, `docker-compose.yml`, `railway.toml`, `vercel.json`, pinned `requirements.txt`, `.github/workflows/ci.yml`, `/health/live`, `/health/ready`, SPA serving) and Phase 8 automated test suite (`14/14` passing on isolated Postgres).
- **Architectural Decisions:** `docs/DECISION_LOG.md` (`DEC-001`–`DEC-005`).
- **Risk Areas Requiring External Review:**
  - `app/routers/auth.py` & `app/services/oidc_service.py` (cookie flags, CSRF double-submit, OIDC claim/tenant validation, account-linking guardrails).
  - `alembic/versions/9f4c2a1b8e30_production_hardening_schema.py` (constraint/index migration on existing data).
  - `app/services/matching.py` & `app/services/scoring.py` (composite weights and missing-data semantics).
  - `Dockerfile` & `railway.toml` (not yet built locally because Docker Desktop daemon is stopped).
- **Test Evidence:** `docs/TEST_REPORT.md` (Run 002) & `docs/evidence/pytest_backend_run.txt` (14/14 pytest PASS, Alembic fresh+downgrade+upgrade PASS, oxlint 0 errors, Vite build PASS, live Uvicorn health/SPA PASS).
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/main...production/backend-hardening`
- **Pull Request Link:** Create/view PR at `https://github.com/NUTTYX4/MatchInfluence/pull/new/production/backend-hardening` (`gh` CLI not installed locally)
- **Review Status:** `EXTERNALLY_REVIEWED_NO_GO` (ChatGPT reviewed `d0f0255`; 11 remediation tasks `EXT-01`–`EXT-11` registered for `CP-03`)
- **Unresolved Review Findings:** `EXT-01` through `EXT-11` (actively being remediated in `CP-03`).

---

## Checkpoint 03 — External Review Remediation (`EXT-01`–`EXT-11`)

- **Checkpoint Name:** `CP-03: External Review Remediation & CI/Docker Verification`
- **Base Revision:** `d0f025592557078245cc887848f20dec86f77ecd` (`CP-02`)
- **Tested Implementation Revision:** `2f83a7b253423651c6343ebaae433675a66fbd44` (`CP-03`)
- **Remote CI Run (All 3 Jobs Passed):** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47617296798 (`frontend-build`: `success`, `backend-tests`: `success`, `docker-build-and-smoke`: `success`)
- **Task IDs:** `EXT-01`, `EXT-02`, `EXT-03`, `EXT-04`, `EXT-05`, `EXT-06`, `EXT-07`, `EXT-08`, `EXT-09`, `EXT-10`, `EXT-11`
- **Summary of Modifications:**
  - `EXT-01`: Added `pythonpath = .` to `pytest.ini`, standardized CI to `python -m pytest -v`, fixed Postgres service healthcheck (`pg_isready -U postgres -d matchinfluence_test`), added `.gitattributes` LF rules for `*.sh`/`Dockerfile`.
  - `EXT-02`: End-to-end Google reCAPTCHA v3 (`GET /auth/config`, `frontend-ui/src/utils/recaptcha.ts`, `Authentication.tsx`, backend action/hostname/score/`challenge_ts` freshness validation).
  - `EXT-03`: Strict `validate_production_startup()` enforcing JWT, secure cookies, CSRF, rate limiting, email verification, SMTP, HTTPS origins, explicit OAuth enablement/callbacks, and reCAPTCHA policy.
  - `EXT-04`: PostgreSQL `SELECT ... FOR UPDATE` locking on refresh rotation and single-use recovery/verification tokens, 24h idle timeout (`user_sessions.last_activity_at`), expired record cleanup helper.
  - `EXT-05`: Cached `PyJWKClient` with timeouts, explicit OAuth enablement, tenant-scoped Microsoft subject `{tid}:{oid}`, never auto-trust `preferred_username` as verified email, `409` explicit-linking guardrail, OAuth cancellation redirect.
  - `EXT-06`: Bounded LRU rate limiter (`Retry-After`), trusted reverse-proxy IP extraction, 1 MB request-size middleware, per-user + global AI limits, password-hash & embedding concurrency semaphores.
  - `EXT-07`: Strict TLS SMTP, bounded retries, persistent `email_outbox` table, prior unused token invalidation, Resend Verification UI.
  - `EXT-08`: Dedicated PostgreSQL connection for advisory lock in `batch_ingestion.py`, finite job deadline, `provider_requests_made` budget tracking including retries, accurate failed/interrupted status.
  - `EXT-09`: Added Linux CI `docker-build-and-smoke` job, updated `railway.toml` (`/health/ready` + `preDeployCommand`), replaced root placeholder `vercel.json` with `frontend-ui/vercel.example.json` + split-deploy docs.
  - `EXT-10`–`EXT-11`: Added 7 targeted CP-03 regression tests (21/21 passing), fixed 2 `npm audit` vulnerabilities (now 0), reconciled 29 skills count, removed outdated `PROJECT_STATE.md`, redacted local paths in `docs/evidence/`.
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/main...production/backend-hardening`
- **Review Status:** `AWAITING_EXTERNAL_REVIEW`

---

## Checkpoint 05 — Security Maintenance (`CP5-SEC`) & Frontend Design Direction (`FE-01`)

- **Checkpoint Name:** `CP-05: Backend pip-audit Security Maintenance & Three Frontend Visual Concepts`
- **Backend Security Branch & Commit:** `production/backend-hardening` @ `dda30348ab8980af84d75691fdc3dfaf74ce629a`
- **Frontend Exploration Branch:** `production/frontend-experience`
- **Summary of Modifications:**
  - **Part A (Security Maintenance):** Upgraded `PyJWT==2.15.1` (17 CVEs fixed), `fastapi==0.165.2` + `starlette==1.10.0` (7 CVEs fixed), `python-dotenv==1.2.4` (1 CVE fixed), `pytest==9.2.0` + `pytest-asyncio==1.5.0` (1 CVE fixed), `chromadb==1.5.9`. Removed unconditional `|| true` from CI `pip-audit`; explicitly documented the 4 no-upstream-fix `chromadb` server-mode advisories (`PYSEC-2026-311`, `3813`, `3814`, `3815`) with review date `2027-01-05` in `docs/SECURITY.md`. Maintained explicit Production Security Backlog.
  - **Part B & C (Frontend Design Exploration):** Captured baseline screenshots of existing UI (`docs/evidence/frontend/baseline/`), wrote `docs/design/CURRENT_UI_AUDIT.md`, created 3 distinct interactive HTML concepts (`Editorial Ledger`, `Graphite Instrument`, `Nordic Studio`) under `docs/design/concepts/`, captured 11 desktop (1440px) & mobile (390px) screenshots under `docs/evidence/frontend/concepts/`, and authored `DESIGN.md` + `docs/FRONTEND_STATUS.md`.
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/production/backend-hardening...production/frontend-experience`
- **Review Status:** `AWAITING_USER_DIRECTION_SELECTION` & `AWAITING_EXTERNAL_REVIEW`
- **Unresolved Review Findings:** Awaiting remote CI confirmation + ChatGPT re-review of `CP-03`.

---

## Checkpoint 04 — Final Backend Verification (`CP4-01`–`CP4-07`)

- **Checkpoint Name:** `CP-04: Final Backend Verification & Strengthened Production Smoke`
- **Base Revision:** `e1924050095f1c7cab624bf788cd8e123f538af6` (`CP-03`)
- **Tested Implementation Revision:** `c293b38a18918d44d4037899cadb63e6c87878d3` (`CP-04`)
- **Final Remote CI Run (All 3 Jobs Passed):** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47618175820 (`frontend-build`: `success`, `backend-tests`: `success`, `docker-build-and-smoke`: `success`)
- **Task IDs:** `CP4-01`, `CP4-02`, `CP4-03`, `CP4-04`, `CP4-05`, `CP4-06`, `CP4-07`
- **Summary of Modifications:**
  - `CP4-01`: Immutable `user_sessions.family_expires_at` absolute ceiling across rotations + throttled 60s `last_activity_at` updates + documented daily cleanup.
  - `CP4-02`: Aligned `scripts/start.sh` `--forwarded-allow-ips` with `TRUST_ALL_PROXIES`/`TRUSTED_PROXY_IPS`; enforced actual streamed request-body size limit (`413`).
  - `CP4-03`: Mandatory reCAPTCHA v3 `score`/`action`/`hostname`/`challenge_ts` fields rejecting malformed provider payloads; retryable script loader in `recaptcha.ts`.
  - `CP4-04`: Alembic `b2c3d4e5f6a7` data migration for legacy Microsoft identities; explicit account linking documented as deferred/unsupported in v3.1 (`409`); verified Microsoft email-verification -> login flow.
  - `CP4-05`: Recoverable `email_outbox` (`body_text` scrubbed on send + `retry_failed_emails`), enforced `SMTP_USE_TLS=true` in prod, added HTTPS Email API adapter (`EMAIL_TRANSPORT=https_api`).
  - `CP4-06`: Added `billable_units_used` accounting (YouTube 1 vs 101 quota units; Apify 1 unit) on `IngestionJob`.
  - `CP4-07`: Strengthened Linux CI with production-mode Docker startup, ChromaDB vector upsert/retrieval across `docker restart`, Postgres `pg_dump`/`psql` backup & restore, `pip-audit`, `npm audit --omit=dev`, and container metrics.
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/main...production/backend-hardening`
- **Review Status:** `AWAITING_EXTERNAL_REVIEW`

---

## Checkpoint 05 — Security Maintenance (`CP5-SEC`) & Frontend Design Direction (`FE-01`)

- **Checkpoint Name:** `CP-05: Backend pip-audit Security Maintenance & Three Frontend Visual Concepts`
- **Backend Security Branch & Commit:** `production/backend-hardening` @ `dda30348ab8980af84d75691fdc3dfaf74ce629a`
- **Frontend Exploration Branch:** `production/frontend-experience`
- **Summary of Modifications:**
  - **Part A (Security Maintenance):** Upgraded `PyJWT==2.15.1` (17 CVEs fixed), `fastapi==0.165.2` + `starlette==1.10.0` (7 CVEs fixed), `python-dotenv==1.2.4` (1 CVE fixed), `pytest==9.2.0` + `pytest-asyncio==1.5.0` (1 CVE fixed), `chromadb==1.5.9`. Removed unconditional `|| true` from CI `pip-audit`; explicitly documented the 4 no-upstream-fix `chromadb` server-mode advisories (`PYSEC-2026-311`, `3813`, `3814`, `3815`) with review date `2027-01-05` in `docs/SECURITY.md`. Maintained explicit Production Security Backlog.
  - **Part B & C (Frontend Design Exploration):** Captured baseline screenshots of existing UI (`docs/evidence/frontend/baseline/`), wrote `docs/design/CURRENT_UI_AUDIT.md`, created 3 distinct interactive HTML concepts (`Editorial Ledger`, `Graphite Instrument`, `Nordic Studio`) under `docs/design/concepts/`, captured 11 desktop (1440px) & mobile (390px) screenshots under `docs/evidence/frontend/concepts/`, and authored `DESIGN.md` + `docs/FRONTEND_STATUS.md`.
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/production/backend-hardening...production/frontend-experience`
- **Review Status:** `AWAITING_USER_DIRECTION_SELECTION` & `AWAITING_EXTERNAL_REVIEW`
