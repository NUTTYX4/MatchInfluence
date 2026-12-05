# MatchInfluence V3 — Executable Task Backlog

**Valid Statuses:** `TODO` | `IN_PROGRESS` | `IMPLEMENTED` | `VERIFIED` | `REVIEWED` | `FAILED` | `BLOCKED` | `DEFERRED`

---

## Phase 0–2: Foundation, Audit & Continuity

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `INIT-01` | 0–1 | Verify environment, install 28 project skills, inspect GitHub branches, create `production/backend-hardening` | High | None | All 28 skills valid in `.agents/skills/`, `docs/TOOLCHAIN.md` sanitized, branch created from `main` (`b2c605d`) | `VERIFIED` | Pending push | Skill frontmatter validation & git branch check | 28/28 `SKILL.md` PASS, `docs/TOOLCHAIN.md` clean | None |
| `INIT-02` | 2 | Complete full repository audit, redacted secret scan, and create persistent continuity docs | Critical | `INIT-01` | `AGENTS.md` and all `docs/*.md` created, sanitized, committed, and pushed | `VERIFIED` | Pending push | Sanitization scan & `git status` check | No secrets/local paths in tracked docs | None |

---

## Phase 3: Authentication & Application Security

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `AUTH-01` | 3 | Implement Argon2id hashing (with bcrypt legacy verify + transparent rehash), password policy, secure single-use hashed recovery & email verification tokens, generic anti-enumeration responses, transactional email service | Critical | `INIT-02`, `DB-01` | Password policy enforced on register/reset; recovery/verification tokens random, hashed in DB, single-use, expiring; generic responses; SMTP/email provider abstraction | `TODO` | — | `pytest` auth registration, login, verify, recovery, expiry, reuse | — | Live SMTP delivery requires company credentials (`BLOCKED` for live send; unit/mocked verified locally) |
| `AUTH-02` | 3 | Implement server-side sessions, short-lived access JWT (15m), refresh token rotation (7d / 30d remember-me) with reuse detection & family revocation, logout/password-change revocation, CSRF protection, rate limiting, strict CORS, security headers, real server-side reCAPTCHA verification | Critical | `AUTH-01` | Server-side session table; refresh rotates & detects reuse; CSRF enforced on state changes; rate limits active; wildcard Vercel CORS removed; security headers present; reCAPTCHA verified server-side | `TODO` | — | `pytest` session expiry, refresh rotation, reuse revocation, CSRF, rate limit, CAPTCHA | — | Live reCAPTCHA secret requires company credentials (mocked in CI) |
| `AUTH-03` | 3 | Fix Google OIDC (authorization code + PKCE + state + nonce; validate signature, iss, aud, exp, nonce, `email_verified`, stable `sub`; remove `dev_` bypass; safe account linking) | Critical | `AUTH-02` | Google OIDC flow verified with mocked JWKS/token exchange; no dev bypass; no auto-link on unverified email | `TODO` | — | `pytest` Google OIDC valid/invalid claims & account linking | — | Live Google OAuth app credentials required from company |
| `AUTH-04` | 3 | Remove Apple SSO completely (backend + `react-apple-signin-auth`) and implement Microsoft Entra ID OIDC (configurable tenant/account types, PKCE, state, nonce, full JWT validation) | Critical | `AUTH-02` | Zero Apple SSO code/deps remain; Microsoft OIDC validates signature, iss, tenant, aud, exp, nonce; safe account linking | `TODO` | — | `pytest` Microsoft OIDC valid/invalid claims & Apple removal check | — | Live Microsoft Entra app credentials required from company |
| `AUTH-05` | 3 | Enforce resource ownership across campaigns, matches, analytics, profiles; protect `/influencers/ingest` and admin endpoints with dedicated admin/service auth; add pagination to `/influencers` and `/campaigns` | Critical | `AUTH-02` | Cross-user access returns 404/403; unauthenticated `/influencers/ingest` and `/influencers` rejected (401/403) | `TODO` | — | `pytest` unauthorized & cross-user authorization suite | — | None |
| `AUTH-06` | 3 | Minimal frontend authentication compatibility: restore session via `/auth/me`, remove fake Guest fallback, add refresh mutex, wire logout & remember-me, replace Apple UI with Microsoft UI, remove `95%` claim, update verification/recovery screens | High | `AUTH-03`, `AUTH-04`, `AUTH-05` | `npm run build` and `tsc` pass; no fake profile fallback; single-flight refresh; Apple removed | `TODO` | — | `tsc -b`, `vite build`, frontend API contract check | — | None |

---

## Phase 4: Database Reliability

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `DB-01` | 4 | Centralize & validate `app/config.py` (fix env precedence: OS env > `.env`), fail-fast production startup checks, managed Postgres SSL & pool config, production-safe SQL logging (`echo=False`), lazy ChromaDB init, separate local DB bootstrap from production Alembic migrations | Critical | `INIT-02` | OS env overrides `.env`; missing prod secrets fail startup; `echo` off by default; SSL configurable | `TODO` | — | `pytest` config precedence & startup validation | — | None |
| `DB-02` | 4 | Add Alembic migration for auth tables (`user_sessions`, `auth_tokens`, `oauth_identities`, user verification/role fields), platform-scoped creator identities `(platform, platform_user_id)` + `(platform, username)`, `match_runs`, `vector_sync_outbox`, `ingestion_jobs`, indexes & constraints; fix UUID handling & validated avatar uploads | High | `DB-01` | Clean `alembic upgrade head` on fresh Postgres DB and upgrade from `b6ea8ede11c7` | `TODO` | — | Fresh & existing-schema Postgres migration tests | — | None |
| `DB-03` | 4 | Implement Postgres-to-ChromaDB outbox synchronization, reconciliation & rebuild CLI/service, embedding dimension validation (384), rejection of invalid/zero vectors, concurrency-safe upserts, preserve known `price_per_post` on refresh | High | `DB-02` | Zero vectors rejected; Chroma failure leaves pending outbox row that reconciles cleanly; refresh preserves existing price when source lacks price | `TODO` | — | `pytest` concurrent ingestion, vector failure & reconciliation, price preservation | — | None |

---

## Phase 5: AI Matching & Scoring Correctness

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `AI-01` | 5 | Fix deterministic scoring & matching mathematics: enforce budget & target reach, normalize ER units consistently, handle missing YouTube engagement & missing pricing explicitly (never 0/free), validate cosine distance & embeddings, handle stale vector references | High | `DB-03` | Deterministic ranking unit & integration tests pass; missing price → `cpe=None`; budget/reach evaluated & reported | `TODO` | — | `pytest` matching math, budget/reach, missing data, empty DB | — | None |
| `AI-02` | 5 | Add `match_run_id`, idempotency, deduplicated analytics aggregation, pagination, typed Pydantic response schemas, lazy `AIEngine` model loading | High | `AI-01` | Repeated match runs do not corrupt/duplicate latest analytics; empty DB handled cleanly | `TODO` | — | `pytest` idempotency, analytics correctness, empty DB | — | None |
| `AI-03` | 5 | Harden LLM services: bounded async concurrency (`Semaphore`), timeouts, safe retries, strict Pydantic validation of AI output, optional explanations (ranking succeeds if LLM fails), require user confirmation before saving AI-suggested campaign parameters, treat scraped text as untrusted input | High | `AI-01` | LLM failure/malformed JSON does not break ranking; `/campaigns/generate` requires explicit confirmation or returns draft | `TODO` | — | `pytest` malformed AI response & provider failure tests | — | None |

---

## Phase 6: Scraper & Background Job Correction

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `JOB-01` | 6 | Replace indefinite crawlers with bounded batch job: finite max profiles, refresh stale creators first, validate provider identities, Postgres advisory lock preventing overlap, exponential backoff, daily/monthly budget caps, authenticated internal ingestion, `ingestion_jobs` audit history, meaningful exit codes, disabled by default (`ENABLE_BACKGROUND_INGESTION=false`) | High | `AUTH-05`, `DB-03` | Job terminates within configured cap; overlap prevented; disabled by default; records run metrics & exit codes | `TODO` | — | `pytest` batch limits, overlap lock, budget cap, disabled-by-default | — | Live YouTube/Apify/Gemini runs require company credentials & budget approval |

---

## Phase 7: Minimal Production Deployment Architecture

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `DEP-01` | 7 | Add multi-stage `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `railway.toml`, optional `vercel.json`, pinned `requirements.txt`, sanitized `.env.example`, startup/migration scripts, `/health/live`, `/health/ready`, structured JSON logging, SPA static serving, remove `keep_alive_loop` | High | `AUTH-06`, `AI-03`, `JOB-01` | Docker image builds cleanly; container starts with Postgres & passes `/health/live` and `/health/ready`; SPA routes do not shadow API routes | `TODO` | — | Docker build, container startup, health check & resource benchmark | — | None |
| `DEP-02` | 7 | Add GitHub Actions CI workflow (`.github/workflows/ci.yml`) running backend `pytest`, frontend `tsc`/`vite build`, and Docker build check | Medium | `DEP-01`, `TEST-01` | Valid workflow file checked in and syntax-verified | `TODO` | — | Local parity check of CI steps | — | None |

---

## Phase 8–9: Automated Testing, Self-Review & Backend Approval Gate

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `TEST-01` | 8 | Build comprehensive automated `pytest` + `httpx` suite against isolated PostgreSQL (Docker) + temporary ChromaDB + mocked external services covering all Phase 8 items; record all results in `docs/TEST_REPORT.md` | Critical | `DEP-01` | All backend integration/unit tests, frontend TS/build, and Docker build pass with real logs | `TODO` | — | Full `pytest` suite + `npm run build` + Docker startup | — | External live provider smoke tests remain `BLOCKED` on company creds |
| `REV-01` | 9 | Perform separate Antigravity self-review pass against baseline & acceptance criteria; write `docs/INDEPENDENT_REVIEW.md`, update `docs/REVIEW_QUEUE.md`, `docs/COMPANY_HANDOVER.md`, push checkpoint & stop at Backend Approval Gate | Critical | `TEST-01` | Self-review documented distinctly from external ChatGPT review; all backend docs current; approval gate summary delivered | `TODO` | — | Re-run critical release tests | — | Awaiting external ChatGPT review & user approval before Phase 10 |

---

## Deferred Tasks (Post-Backend Approval Gate — Phases 10–13)

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `FE-01` | 10 | Create `production/frontend-experience` from approved backend checkpoint; establish 3 Hallmark SaaS design directions & document approved direction in `DESIGN.md` | High | `REV-01` + User Approval | User approves visual direction before extensive UI implementation | `DEFERRED` | — | Design review gate | — | Blocked by Backend Approval Gate |
| `FE-02` | 10–11 | Redesign & integrate all screens using Hallmark/Astryx/21st/Hairline/Unslop/Vercel guidelines; Playwright visual verification at 320/390/768/1024/1440px in `docs/evidence/frontend/` | High | `FE-01` | All screens wired to real APIs, zero console errors, responsive & a11y verified | `DEFERRED` | — | Playwright multi-viewport + `tsc` + `vite build` | — | Blocked by Backend Approval Gate |
| `REL-01` | 12–13 | Finalize company deployment handover & Phase 13 release review (GO / CONDITIONAL GO / NO-GO) | High | `FE-02` | Complete handover + verified local release readiness | `DEFERRED` | — | Full end-to-end release verification | — | Blocked by Backend Approval Gate |
