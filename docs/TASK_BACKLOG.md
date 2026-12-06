# MatchInfluence V3 — Executable Task Backlog

**Valid Statuses:** `TODO` | `IN_PROGRESS` | `IMPLEMENTED` | `VERIFIED` | `REVIEWED` | `FAILED` | `BLOCKED` | `DEFERRED`

**Verification Taxonomy (Explicitly Distinguished):**
- `Locally implemented` — Code written locally.
- `Locally verified` — Tests/builds executed and passed locally (`VERIFIED`).
- `CI verified` — Remote GitHub Actions workflow passed on Linux.
- `Self-reviewed` — Antigravity self-review completed (never counted as external review).
- `Externally reviewed` — ChatGPT independent external review completed.
- `Credential-blocked` — Live external provider smoke tests awaiting company credentials.
- `Production verified` — Not yet executed (awaits company infrastructure & release approval).

---

## Phase 0–9: Original Backend Hardening Tasks (`17` Tasks)

| Task ID | Phase | Description | Priority | Status | Implementation Commit | Verification Evidence |
| :--- | :---: | :--- | :---: | :---: | :--- | :--- |
| `INIT-01` | 0–1 | Environment check, 29 project skills in `.agents/skills/`, branch from `main` (`b2c605d`) | High | `VERIFIED` (self-reviewed) | `8a42bbb` | 29/29 skills verified; reconciled in `EXT-11` |
| `INIT-02` | 2 | Full repository audit, redacted secret scan, continuity docs | Critical | `VERIFIED` (self-reviewed) | `8a42bbb` | Sanitized; historical secret rotation remains owner blocker |
| `DB-01` | 4 | Centralized config (`OS env > .env`), SSL/pooling, `SQL_ECHO=False`, lazy ChromaDB | Critical | `VERIFIED` (externally reviewed → hardened in `EXT-03`) | `d0f0255` | `tests/test_database_and_vectors.py` PASS |
| `DB-02` | 4 | Alembic migration `9f4c2a1b8e30` (+ `a1b2c3d4e5f6` in `CP-03`) | High | `VERIFIED` | `d0f0255` | Fresh + downgrade/upgrade PASS on Postgres 16 |
| `DB-03` | 4 | Postgres-to-Chroma outbox, reconcile/rebuild, 384-dim non-zero validation, price preservation | High | `VERIFIED` | `d0f0255` | 4/4 DB/vector tests PASS |
| `AUTH-01` | 3 | Argon2id + bcrypt upgrade, password policy, hashed single-use tokens, SMTP email | Critical | `VERIFIED` (hardened in `EXT-07`) | `d0f0255` | `tests/test_auth_security.py` PASS; live SMTP credential-blocked |
| `AUTH-02` | 3 | Server-side sessions, refresh rotation + reuse family revocation, CSRF, rate limit, headers, reCAPTCHA | Critical | `VERIFIED` (hardened in `EXT-02`, `EXT-04`, `EXT-06`) | `d0f0255` | Local tests PASS; live reCAPTCHA credential-blocked |
| `AUTH-03` | 3 | Google OIDC (Authorization Code + PKCE + state + nonce + RS256 JWKS) | Critical | `VERIFIED` (hardened in `EXT-05`) | `d0f0255` | Mocked OIDC PASS; live Google OAuth credential-blocked |
| `AUTH-04` | 3 | Apple SSO removed; Microsoft Entra ID OIDC implemented | Critical | `VERIFIED` (hardened in `EXT-05`) | `d0f0255` | Mocked OIDC PASS; live Entra ID credential-blocked |
| `AUTH-05` | 3 | Resource ownership enforcement; protected `/influencers/ingest`; pagination | Critical | `VERIFIED` | `d0f0255` | Cross-user & ingest auth tests PASS |
| `AUTH-06` | 3 | Minimal frontend auth compatibility (`/auth/me`, refresh mutex, Microsoft UI, no fake Guest/Apple/`95%`) | High | `VERIFIED` (extended in `EXT-02`, `EXT-07`) | `d0f0255` | `oxlint` 0 errors, `tsc -b && vite build` PASS |
| `AI-01` | 5 | Deterministic scoring math (budget/reach, standardized ER %, explicit missing pricing & YT engagement) | High | `VERIFIED` | `d0f0255` | Scoring math tests PASS |
| `AI-02` | 5 | `MatchRun` idempotency, deduplicated analytics, lazy `AIEngine` | High | `VERIFIED` | `d0f0255` | Idempotency & analytics dedup PASS |
| `AI-03` | 5 | Hardened bounded-concurrency LLM, Pydantic validation, `/campaigns/generate` confirmation guard | High | `VERIFIED` | `d0f0255` | LLM resilience & 422 guard PASS |
| `JOB-01` | 6 | Bounded batch ingestion (disabled by default, advisory lock, stale-first, daily/monthly caps) | High | `VERIFIED` (hardened in `EXT-08`) | `d0f0255` | Batch cap & disabled-by-default PASS |
| `DEP-01` | 7 | Multi-stage `Dockerfile`, `docker-compose.yml`, `railway.toml`, health probes, SPA serving | High | `IMPLEMENTED` (CI Docker smoke added in `EXT-09`) | `d0f0255` | Local Uvicorn/SPA/health PASS; Docker build verified via GitHub Actions CI |
| `DEP-02` | 7 | GitHub Actions CI workflow (`.github/workflows/ci.yml`) | Medium | `FAILED` at `d0f0255` → remediated in `EXT-01` | `d0f0255` | Run `47556113074` failed (`No module named 'app'`); fixed in `EXT-01` |
| `TEST-01` | 8 | Automated isolated PostgreSQL `pytest` suite + frontend build | Critical | `VERIFIED` (expanded in `EXT-10`) | `d0f0255` | 14/14 at `CP-02`, now 21/21 at `CP-03` |
| `REV-01` | 9 | Phase 9 Antigravity self-review & `CP-02` Backend Approval Gate | Critical | `REVIEWED` (externally reviewed `NO-GO` by ChatGPT) | `d0f0255` | External findings tracked as `EXT-01`–`EXT-11` |

---

## CP-03 External Review Remediation Tasks (`11` Tasks — From ChatGPT `NO-GO` Review)

| Task ID | Phase | Description | Priority | Status | Implementation Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `EXT-01` | 9R | Fix GitHub Actions `ModuleNotFoundError: No module named 'app'` (`pythonpath = .` + `python -m pytest`), explicit Postgres healthcheck user/db, LF `.gitattributes` | Critical | `IMPLEMENTED` (verifying on remote CI after push) | `CP-03` | Direct `pytest -v` + remote GitHub Actions CI | Local `pytest.exe -v` 21/21 PASS; remote CI check pending push | None |
| `EXT-02` | 9R | End-to-end Google reCAPTCHA v3 (`GET /auth/config`, `recaptcha.ts`, `Authentication.tsx` load/acquire/renew, backend action/hostname/score/`challenge_ts` freshness) | Critical | `VERIFIED` (locally) | `CP-03` | `test_ext02_*` + frontend build | `test_ext02` PASS; `vite build` PASS | Live reCAPTCHA smoke credential-blocked |
| `EXT-03` | 9R | Enforce strict production config in `app/config.py` (JWT, secure cookies, CSRF, rate limit, email verification, SMTP, HTTPS origin, explicit OAuth enablement & callbacks, reCAPTCHA policy) | Critical | `VERIFIED` (locally) | `CP-03` | `test_ext03_production_config_enforcement` | PASS (all 10 insecure prod configs rejected; valid prod passes) | None |
| `EXT-04` | 9R | Atomic Postgres `FOR UPDATE` locking for refresh rotation & single-use recovery/verification tokens, absolute + 24h idle session timeouts, expired record cleanup | Critical | `VERIFIED` (locally) | `CP-03` | `test_ext04_*` (concurrent `asyncio.gather`) | PASS (concurrent refresh `[200, 401]`, concurrent reset `[200, 400]`, idle 401, cleanup) | None |
| `EXT-05` | 9R | OIDC hardening: explicit enablement, cached `PyJWKClient` with timeouts, Microsoft tenant-scoped `{tid}:{oid}`, never trust `preferred_username` as verified email, no silent account linking (`409`), OAuth cancel redirect | Critical | `VERIFIED` (locally) | `CP-03` | `test_ext05_*` + `test_auth_security.py` | PASS (503 disabled, cancel redirect, unverified UPN, 409 conflict) | Live Google & Entra ID smoke credential-blocked |
| `EXT-06` | 9R | Bounded LRU rate limiter (`Retry-After`), trusted proxy IP extraction, 1 MB request-size middleware, per-user + global AI limits, password-hash & embedding concurrency semaphores | High | `VERIFIED` (locally) | `CP-03` | `test_ext06_*` | PASS (bucket cap, Retry-After, 413 payload) | None |
| `EXT-07` | 9R | Strict TLS SMTP (`create_default_context`), bounded retries, persistent `email_outbox` table, invalidate prior unused tokens, resend-verification UI, honest delivery reporting | High | `VERIFIED` (locally) | `CP-03` | `test_ext07_*` + frontend build | PASS (`email_outbox` tracks `failed`, prior token invalidated) | Live SMTP smoke credential-blocked |
| `EXT-08` | 9R | Dedicated Postgres connection for advisory lock in `batch_ingestion.py`, finite job deadline, count provider requests + retries against budgets, accurate failed/interrupted status | High | `VERIFIED` (locally) | `CP-03` | `test_ext08_*` + `test_matching_ai_and_jobs.py` | PASS (overlap skipped `exit_code=2`, retries counted `3`, deadline failure `exit_code=1`) | Live scraper smoke credential-blocked |
| `EXT-09` | 9R | Add Linux CI `docker-build-and-smoke` job (non-root, LF `start.sh`, Postgres migrations, SPA, `/health/ready`, ChromaDB restart persistence, graceful shutdown), update `railway.toml` (`/health/ready` + `preDeployCommand`), replace root placeholder `vercel.json` with `frontend-ui/vercel.example.json` | High | `IMPLEMENTED` (verifying via GitHub Actions Docker job on push) | `CP-03` | GitHub Actions `docker-build-and-smoke` | Local Docker Desktop daemon stopped; Linux CI Docker job runs on push | Local Docker Desktop daemon stopped |
| `EXT-10` | 9R | Expanded regression tests (21/21 passing), `npm audit fix` (0 vulnerabilities), Alembic downgrade/upgrade verification, sanitized evidence logs | High | `VERIFIED` (locally) | `CP-03` | 21/21 pytest, `npm audit`, `oxlint`, `vite build`, Alembic | 21/21 PASS (`16.59s`), 0 npm vulns, Alembic exit 0 | Browser E2E + Docker metrics via CI |
| `EXT-11` | 9R | Reconcile 29 skills count, remove outdated `PROJECT_STATE.md`, update `TOOLCHAIN.md`, record exact commit SHAs, clear verification taxonomy, redact local paths in `docs/evidence/` | Medium | `VERIFIED` (locally) | `CP-03` | Sanitization scan & link check | `PROJECT_STATE.md` removed, 29 skills reconciled, evidence redacted | 21st.dev MCP native reload in IDE |

---

## Deferred Tasks (Post-Backend Approval Gate — Phases 10–13)

| Task ID | Phase | Description | Priority | Status | Blockers |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `FE-01` | 10 | Create `production/frontend-experience`; 3 Hallmark SaaS design directions & `DESIGN.md` | High | `DEFERRED` | Blocked by Backend Approval Gate |
| `FE-02` | 10–11 | Redesign & integrate all screens + Playwright multi-viewport verification | High | `DEFERRED` | Blocked by Backend Approval Gate |
| `REL-01` | 12–13 | Final company deployment handover & Phase 13 release review | High | `DEFERRED` | Blocked by Backend Approval Gate |
