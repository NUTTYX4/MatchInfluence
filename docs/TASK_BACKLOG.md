# MatchInfluence V3 — Executable Task Backlog

**Valid Statuses:** `TODO` | `IN_PROGRESS` | `IMPLEMENTED` | `VERIFIED` | `REVIEWED` | `FAILED` | `BLOCKED` | `DEFERRED`

> **Review Distinction:** `REVIEWED` in this table reflects **Antigravity Self-Review** only where noted; external ChatGPT review is tracked separately in `docs/INDEPENDENT_REVIEW.md` and `docs/REVIEW_QUEUE.md`.

---

## Phase 0–2: Foundation, Audit & Continuity

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `INIT-01` | 0–1 | Verify environment, install 28 project skills, inspect GitHub branches, create `production/backend-hardening` | High | None | 28 skills valid in `.agents/skills/`, `docs/TOOLCHAIN.md` sanitized, branch from `main` (`b2c605d`) | `REVIEWED` (self) | `8a42bbb` | Skill frontmatter & git branch check | 28/28 `SKILL.md` PASS | None |
| `INIT-02` | 2 | Full repository audit, redacted secret scan, persistent continuity docs | Critical | `INIT-01` | `AGENTS.md` and `docs/*.md` committed and pushed | `REVIEWED` (self) | `8a42bbb` | Sanitization scan | Clean, no secrets/local paths | None |

---

## Phase 3: Authentication & Application Security

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `AUTH-01` | 3 | Argon2id hashing + bcrypt legacy upgrade, password policy, hashed single-use recovery & verification tokens, anti-enumeration, SMTP email service | Critical | `DB-01`, `DB-02` | Policy enforced; tokens hashed/single-use/expiring; generic responses | `VERIFIED` | Pending CP-02 push | `tests/test_auth_security.py` | 4/4 auth/recovery/bcrypt tests PASS (`docs/evidence/pytest_backend_run.txt`) | Live SMTP send `BLOCKED` on company creds |
| `AUTH-02` | 3 | Server-side sessions, 15m access JWT, refresh rotation + reuse family revocation, logout/reset revocation, remember-me, CSRF, rate limiting, strict CORS, security headers, real reCAPTCHA | Critical | `AUTH-01` | All session, CSRF, rate limit, header, reCAPTCHA checks pass | `VERIFIED` | Pending CP-02 push | `tests/test_auth_security.py` | Rotation, reuse revocation, CSRF, rate limit, reCAPTCHA PASS | Live reCAPTCHA secret `BLOCKED` on company creds |
| `AUTH-03` | 3 | Google OIDC (Authorization Code + PKCE + state + nonce + RS256 JWKS validation + safe linking; `dev_` bypass removed) | Critical | `AUTH-02` | Valid RS256 ID token succeeds; invalid claims rejected | `VERIFIED` | Pending CP-02 push | `tests/test_auth_security.py` | `test_google_and_microsoft_oidc_flows_and_validation` PASS | Live Google OAuth app `BLOCKED` on company creds |
| `AUTH-04` | 3 | Remove Apple SSO completely; implement Microsoft Entra ID OIDC (configurable tenant, PKCE, state, nonce, RS256 validation) | Critical | `AUTH-02` | Zero Apple refs/deps; Microsoft OIDC verified | `VERIFIED` | Pending CP-02 push | `tests/test_auth_security.py` + grep check | Microsoft OIDC PASS; grep confirms 0 Apple refs | Live Entra ID app `BLOCKED` on company creds |
| `AUTH-05` | 3 | Resource ownership enforcement; protected `/influencers/ingest` (service key or admin); paginated `/influencers` & `/campaigns` | Critical | `AUTH-02` | Cross-user access returns 404; unauth/non-admin ingest returns 401/403 | `VERIFIED` | Pending CP-02 push | `tests/test_auth_security.py` | `test_authorization_cross_user_isolation_and_protected_ingestion` PASS | None |
| `AUTH-06` | 3 | Minimal frontend auth compatibility: `/auth/me` restore, remove fake Guest & Apple UI, single-flight refresh mutex, CSRF header, logout, remember-me, Microsoft button, remove `95%` claim | High | `AUTH-03`..`AUTH-05` | `oxlint` 0 errors, `tsc -b && vite build` PASS | `VERIFIED` | Pending CP-02 push | `npm run lint`, `npm run build` | `oxlint` 0 warnings/0 errors; Vite built in 261ms | None |

---

## Phase 4: Database Reliability

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `DB-01` | 4 | Centralized validated config (OS env > `.env`), production fail-fast checks, SSL & pool config, `SQL_ECHO=False`, lazy ChromaDB init, separated local DB bootstrap | Critical | `INIT-02` | Precedence & prod fail-fast verified | `VERIFIED` | Pending CP-02 push | `tests/test_database_and_vectors.py` | `test_config_precedence_and_production_startup_validation` PASS | None |
| `DB-02` | 4 | Alembic migration `9f4c2a1b8e30` (auth tables, platform-scoped creator identities, `match_runs`, `vector_sync_outbox`, `ingestion_jobs`, indexes, avatar validation) | High | `DB-01` | Fresh `upgrade head`, downgrade to `b6ea8ede11c7`, and re-upgrade PASS | `VERIFIED` | Pending CP-02 push | Alembic fresh + downgrade/upgrade on Postgres | `ALEMBIC_EXIT=0` on isolated PostgreSQL | None |
| `DB-03` | 4 | Postgres-to-ChromaDB outbox sync, reconcile & rebuild CLI, 384-dim & non-zero embedding validation, concurrency-safe upserts, price preservation on refresh | High | `DB-02` | Zero vectors rejected; outbox recovers; price preserved | `VERIFIED` | Pending CP-02 push | `tests/test_database_and_vectors.py` | 4/4 DB & vector tests PASS | None |

---

## Phase 5: AI Matching & Scoring Correctness

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `AI-01` | 5 | Deterministic scoring & matching math: budget & reach evaluation, standardized ER %, explicit missing pricing (`cpe=None`) & missing YouTube engagement, bounded cosine similarity | High | `DB-03` | Deterministic math & missing-data tests pass | `VERIFIED` | Pending CP-02 push | `tests/test_matching_ai_and_jobs.py` | `test_scoring_mathematics_budget_reach_and_missing_data` PASS | None |
| `AI-02` | 5 | `MatchRun` idempotency, deduplicated latest-run analytics, pagination, typed schemas, lazy `AIEngine` | High | `AI-01` | Repeated matches do not duplicate analytics; empty DB safe | `VERIFIED` | Pending CP-02 push | `tests/test_matching_ai_and_jobs.py` | Idempotency & analytics dedup PASS | None |
| `AI-03` | 5 | Hardened LLM services: bounded concurrency, timeouts, safe retries, Pydantic validation, optional explanations, `/campaigns/generate` confirmation guard, untrusted text sanitization | High | `AI-01` | LLM failure doesn't break ranking; incomplete generate returns 422 | `VERIFIED` | Pending CP-02 push | `tests/test_matching_ai_and_jobs.py` | Malformed/unavailable LLM & 422 confirmation PASS | Live LLM calls `BLOCKED` on company creds |

---

## Phase 6: Scraper & Background Job Correction

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `JOB-01` | 6 | Bounded batch ingestion (`app/services/batch_ingestion.py`): disabled by default, Postgres advisory lock, stale-first refresh, per-run/daily/monthly caps, backoff, `ingestion_jobs` history, exit codes | High | `AUTH-05`, `DB-03` | Disabled by default; respects caps & stale-first order | `VERIFIED` | Pending CP-02 push | `tests/test_matching_ai_and_jobs.py` | `test_bounded_background_ingestion_disabled_by_default_and_caps` PASS | Live scraper runs `BLOCKED` on company creds & budget |

---

## Phase 7: Minimal Production Deployment Architecture

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `DEP-01` | 7 | Multi-stage `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `railway.toml`, `vercel.json`, pinned `requirements.txt`, `.env.example`, `scripts/start.sh`, `/health/live`, `/health/ready`, JSON logging, SPA serving, removed `keep_alive_loop` | High | `AUTH-06`, `AI-03`, `JOB-01` | Live Uvicorn + SPA + health probes pass; Docker build verified | `IMPLEMENTED` | Pending CP-02 push | Live startup/health/SPA + `docker build` | Uvicorn startup 2.49s, `/health/live` 200, `/health/ready` 200, SPA 200; **`docker build` NOT YET RUN** (Docker Desktop daemon stopped locally) | Start Docker Desktop locally or trigger GitHub Actions CI |
| `DEP-02` | 7 | GitHub Actions CI workflow (`.github/workflows/ci.yml`) running backend `pytest`, frontend lint/build | Medium | `DEP-01`, `TEST-01` | Workflow checked in and passes on GitHub Actions | `IMPLEMENTED` | Pending CP-02 push | Local parity + GitHub Actions run | Local parity commands all PASS; awaiting GitHub Actions trigger on push | Remote CI execution upon push |

---

## Phase 8–9: Automated Testing, Self-Review & Backend Approval Gate

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `TEST-01` | 8 | Automated `pytest` + `httpx` suite against isolated PostgreSQL + temporary ChromaDB + mocked externals + frontend lint/build | Critical | `DEP-01` | All automated backend & frontend tests pass with evidence logged | `VERIFIED` | Pending CP-02 push | `pytest -v`, `npm run lint`, `npm run build` | 14/14 pytest PASS (12.24s), oxlint 0 errors, Vite build PASS | Live external providers `BLOCKED` on company creds |
| `REV-01` | 9 | Separate Antigravity self-review pass (`docs/INDEPENDENT_REVIEW.md`), update `REVIEW_QUEUE.md`, `COMPANY_HANDOVER.md`, push checkpoint & stop at Backend Approval Gate | Critical | `TEST-01` | Self-review recorded distinctly from external ChatGPT review; approval gate report delivered | `VERIFIED` | Pending CP-02 push | Diff review + bypass grep + release test re-run | Zero legacy bypasses/Apple refs; self-review logged | Awaiting external ChatGPT review & user approval before Phase 10 |

---

## Deferred Tasks (Post-Backend Approval Gate — Phases 10–13)

| Task ID | Phase | Description | Priority | Dependencies | Acceptance Criteria | Status | Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `FE-01` | 10 | Create `production/frontend-experience`; establish 3 Hallmark SaaS design directions & document approved direction in `DESIGN.md` | High | `REV-01` + User Approval | User approves visual direction | `DEFERRED` | — | Design review gate | — | Blocked by Backend Approval Gate |
| `FE-02` | 10–11 | Redesign & integrate all screens; Playwright multi-viewport verification (320/390/768/1024/1440px) in `docs/evidence/frontend/` | High | `FE-01` | All screens wired & visually verified | `DEFERRED` | — | Playwright + build | — | Blocked by Backend Approval Gate |
| `REL-01` | 12–13 | Finalize company deployment handover & Phase 13 release review (GO / CONDITIONAL GO / NO-GO) | High | `FE-02` | Complete handover & release gate | `DEFERRED` | — | Full release verification | — | Blocked by Backend Approval Gate |
