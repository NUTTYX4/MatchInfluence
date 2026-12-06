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
| `DEP-01` | 7 | Multi-stage `Dockerfile`, `docker-compose.yml`, `railway.toml`, health probes, SPA serving | High | `VERIFIED` (CI verified) | `d0f0255` / `2f83a7b` | Local Uvicorn/SPA/health PASS + GitHub Actions `docker-build-and-smoke` PASS (run `47617296798`) |
| `DEP-02` | 7 | GitHub Actions CI workflow (`.github/workflows/ci.yml`) | Medium | `VERIFIED` (CI verified via `EXT-01`) | `d0f0255` / `2f83a7b` | Run `47556113074` failed (`No module named 'app'`); fixed & passed in run `47617296798` |
| `TEST-01` | 8 | Automated isolated PostgreSQL `pytest` suite + frontend build | Critical | `VERIFIED` (expanded in `EXT-10`) | `d0f0255` | 14/14 at `CP-02`, now 21/21 at `CP-03` |
| `REV-01` | 9 | Phase 9 Antigravity self-review & `CP-02` Backend Approval Gate | Critical | `REVIEWED` (externally reviewed `NO-GO` by ChatGPT) | `d0f0255` | External findings tracked as `EXT-01`–`EXT-11` |

---

## CP-03 External Review Remediation Tasks (`11` Tasks — From ChatGPT `NO-GO` Review)

| Task ID | Phase | Description | Priority | Status | Implementation Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `EXT-01` | 9R | Fix GitHub Actions `ModuleNotFoundError: No module named 'app'` (`pythonpath = .` + `python -m pytest`), explicit Postgres healthcheck user/db, LF `.gitattributes` | Critical | `VERIFIED` (CI verified) | `2f83a7b` | Direct `pytest -v` + remote GitHub Actions CI | Local 21/21 PASS + remote CI run `47617296798` `backend-tests` `success` | None |
| `EXT-02` | 9R | End-to-end Google reCAPTCHA v3 (`GET /auth/config`, `recaptcha.ts`, `Authentication.tsx` load/acquire/renew, backend action/hostname/score/`challenge_ts` freshness) | Critical | `VERIFIED` (locally) | `2f83a7b` | `test_ext02_*` + frontend build | `test_ext02` PASS; `vite build` PASS | Live reCAPTCHA smoke credential-blocked |
| `EXT-03` | 9R | Enforce strict production config in `app/config.py` (JWT, secure cookies, CSRF, rate limit, email verification, SMTP, HTTPS origin, explicit OAuth enablement & callbacks, reCAPTCHA policy) | Critical | `VERIFIED` (locally) | `2f83a7b` | `test_ext03_production_config_enforcement` | PASS (all 10 insecure prod configs rejected; valid prod passes) | None |
| `EXT-04` | 9R | Atomic Postgres `FOR UPDATE` locking for refresh rotation & single-use recovery/verification tokens, absolute + 24h idle session timeouts, expired record cleanup | Critical | `VERIFIED` (locally) | `2f83a7b` | `test_ext04_*` (concurrent `asyncio.gather`) | PASS (concurrent refresh `[200, 401]`, concurrent reset `[200, 400]`, idle 401, cleanup) | None |
| `EXT-05` | 9R | OIDC hardening: explicit enablement, cached `PyJWKClient` with timeouts, Microsoft tenant-scoped `{tid}:{oid}`, never trust `preferred_username` as verified email, no silent account linking (`409`), OAuth cancel redirect | Critical | `VERIFIED` (locally) | `2f83a7b` | `test_ext05_*` + `test_auth_security.py` | PASS (503 disabled, cancel redirect, unverified UPN, 409 conflict) | Live Google & Entra ID smoke credential-blocked |
| `EXT-06` | 9R | Bounded LRU rate limiter (`Retry-After`), trusted proxy IP extraction, 1 MB request-size middleware, per-user + global AI limits, password-hash & embedding concurrency semaphores | High | `VERIFIED` (locally) | `2f83a7b` | `test_ext06_*` | PASS (bucket cap, Retry-After, 413 payload) | None |
| `EXT-07` | 9R | Strict TLS SMTP (`create_default_context`), bounded retries, persistent `email_outbox` table, invalidate prior unused tokens, resend-verification UI, honest delivery reporting | High | `VERIFIED` (locally) | `2f83a7b` | `test_ext07_*` + frontend build | PASS (`email_outbox` tracks `failed`, prior token invalidated) | Live SMTP smoke credential-blocked |
| `EXT-08` | 9R | Dedicated Postgres connection for advisory lock in `batch_ingestion.py`, finite job deadline, count provider requests + retries against budgets, accurate failed/interrupted status | High | `VERIFIED` (locally) | `2f83a7b` | `test_ext08_*` + `test_matching_ai_and_jobs.py` | PASS (overlap skipped `exit_code=2`, retries counted `3`, deadline failure `exit_code=1`) | Live scraper smoke credential-blocked |
| `EXT-09` | 9R | Add Linux CI `docker-build-and-smoke` job (non-root, LF `start.sh`, Postgres migrations, SPA, `/health/ready`, ChromaDB restart persistence, graceful shutdown), update `railway.toml` (`/health/ready` + `preDeployCommand`), replace root placeholder `vercel.json` with `frontend-ui/vercel.example.json` | High | `VERIFIED` (CI verified) | `2f83a7b` | GitHub Actions `docker-build-and-smoke` | Remote CI run `47617296798` `docker-build-and-smoke` `success` | None |
| `EXT-10` | 9R | Expanded regression tests (21/21 passing), `npm audit fix` (0 vulnerabilities), Alembic downgrade/upgrade verification, sanitized evidence logs | High | `VERIFIED` (locally) | `2f83a7b` | 21/21 pytest, `npm audit`, `oxlint`, `vite build`, Alembic | 21/21 PASS (`16.59s`), 0 npm vulns, Alembic exit 0 | Browser E2E + Docker metrics via CI |
| `EXT-11` | 9R | Reconcile 29 skills count, remove outdated `PROJECT_STATE.md`, update `TOOLCHAIN.md`, record exact commit SHAs, clear verification taxonomy, redact local paths in `docs/evidence/` | Medium | `VERIFIED` (locally) | `2f83a7b` | Sanitization scan & link check | `PROJECT_STATE.md` removed, 29 skills reconciled, evidence redacted | 21st.dev MCP native reload in IDE |

---

## CP-04 Final Backend Verification Tasks (`7` Tasks)

| Task ID | Phase | Description | Priority | Status | Implementation Commit | Required Tests | Verification Evidence | Blockers |
| :--- | :---: | :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `CP4-01` | 9F | Enforce absolute session-family expiry (`family_expires_at`), throttled `last_activity_at` idle updates on authenticated requests, scheduled cleanup runbook | High | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_01_*` | PASS locally & CI run `47618175820` | None |
| `CP4-02` | 9F | Align `scripts/start.sh` `--forwarded-allow-ips` with `TRUST_ALL_PROXIES`/`TRUSTED_PROXY_IPS`; enforce streamed request-body size limit (`413`); verify untrusted proxy cannot bypass rate limit | High | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_02_*` | PASS locally & CI run `47618175820` | None |
| `CP4-03` | 9F | Require mandatory reCAPTCHA v3 `score`, `action`, `hostname`, `challenge_ts` fields; retryable client script loader in `recaptcha.ts` | High | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_03_*` + `vite build` | PASS locally & CI run `47618175820` | Live reCAPTCHA smoke credential-blocked |
| `CP4-04` | 9F | Alembic `b2c3d4e5f6a7` data migration for legacy Microsoft identities (`{tid}:{subject}`), document explicit account linking deferred in v3.1 (`409`), verify unverified Microsoft user verification -> login flow | High | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_04_*` + Alembic downgrade/upgrade | PASS locally & CI run `47618175820` | Live Entra ID / Google OAuth credential-blocked |
| `CP4-05` | 9F | Recoverable `email_outbox` (`body_text` scrubbed on send + `retry_failed_emails`), enforce `SMTP_USE_TLS=true` in prod, add HTTPS Email API adapter (`EMAIL_TRANSPORT=https_api`) | High | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_05_*` | PASS locally & CI run `47618175820` | Live SMTP/API smoke credential-blocked |
| `CP4-06` | 9F | Track `billable_units_used` separately from `profiles_attempted` & `provider_requests_made` (YouTube 1 vs 101 units; Apify 1 unit); keep background ingestion disabled by default | Medium | `VERIFIED` (CI verified) | `c293b38` | `test_cp4_06_*` | PASS locally & CI run `47618175820` | Live scraper smoke credential-blocked |
| `CP4-07` | 9F | Strengthen CI: production-mode Docker startup, ChromaDB vector persistence across `docker restart`, Postgres `pg_dump`/`psql` backup & restore, `pip-audit`, `npm audit --omit=dev`, container benchmarks | High | `VERIFIED` (CI verified) | `c293b38` | GitHub Actions `CP-04` run | Remote CI run `47618175820` all 3 jobs `success` | Playwright live browser E2E deferred to Phase 11 / staging |

---

## Deferred Tasks (Post-Backend Approval Gate — Phases 10–13)

| Task ID | Phase | Description | Priority | Status | Blockers |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `FE-01` | 10 | Create `production/frontend-experience`; 3 Hallmark SaaS design directions, baseline audit, screenshots & `DESIGN.md` | High | `VERIFIED` (awaiting user direction selection) | `CP-05` |
| `FE-02` | 10–11 | Redesign & integrate all screens + Playwright multi-viewport verification | High | `DEFERRED` | Blocked by Design Direction Approval Gate |
| `REL-01` | 12–13 | Final company deployment handover & Phase 13 release review | High | `DEFERRED` | Blocked by Phase 11 & Production Security Backlog |


---

## CP-07 / CP-08 Frontend Tasks

| Task ID | Description | Status | Evidence |
| :--- | :--- | :---: | :--- |
| `FE-02` | Lavender Glass React redesign and live API integration (`CP-07`, `44304a2`) | `VERIFIED` (CI verified, run `47624102147`; externally reviewed: functional foundation accepted, visual approval withheld) | 36/36 viewport checks, 27/27 pytest |
| `CP8-01` | Optical glass material system: translucent multi-stop fills, masked specular rims, progressive Chromium SVG refraction (`LiquidGlassFilters.tsx`), reduced-transparency fallbacks | `IMPLEMENTED` + locally `VERIFIED` (screenshots inspected) | `docs/evidence/frontend/liquid-glass-refinement/` |
| `CP8-02` | Shared moving spring lens (`useSpringRect.ts`) for segmented controls, platform filter, sidebar nav and command palette | `IMPLEMENTED` + locally `VERIFIED` (rapid-reversal test) | `cp08-verification-metrics.json` |
| `CP8-03` | Shell refinements: scroll-edge topbar, expanding quick search, popover/sheet/palette exit transitions, focus trap | `IMPLEMENTED` + locally `VERIFIED` | Playwright scenarios 01, 04, 05 |
| `CP8-04` | Mobile density: compact 2x2 metric grid, search and results above the fold at 390x844 | `IMPLEMENTED` + locally `VERIFIED` | `searchTop=412`, `tableTop=692` |
| `CP8-05` | Reproducible Playwright motion suite (`scripts/verify_liquid_glass_cp08.mjs`) and 7 `.webm` recordings | `IMPLEMENTED` + locally `VERIFIED` | 36/36 viewports, 0 console errors |
| `CP8-06` | Firefox/WebKit fallback verification | `BLOCKED` (browsers not installed locally) | Not executed |
| `CP8-07` | Final visual approval | `AWAITING_EXTERNAL_REVIEW` | Not reviewed |

## CP-09 acceptance

| ID | Priority | Depends on | Acceptance | Status | Implementation | Evidence |
|---|---|---|---|---|---|---|
| CP-09A | High | CP-08 | Report actual outcomes for all eight providers and local readiness | VERIFIED | This checkpoint | [Provider report](PROVIDER_VERIFICATION.md) |
| CP-09B | High | CP-09A | Verify sidebar and state switching in-browser with targeted visual evidence | TODO | Pending | Pending |
| CP-09C | High | CP-09A | Reproducible startup and real email, OAuth and CAPTCHA lifecycle | BLOCKED | Pending | Sender and consent pending. Startup can proceed. |
| CP-09D | High | CP-09C | Live campaign, approved ingestion, matching and analytics | BLOCKED | Pending | LLM availability, QA access and ingestion approval |
| CP-09E | High | CP-09B–D | Local release gates and external review handoff | TODO | Pending | Pending |

## CP-09B checkpoint update

CP-09B sidebar, shared lens and navigation/authentication copy are implemented and verified by the targeted fixture. Broader screen and interaction checks carry forward to CP-09E. The focused implementation commit is identified by `[CP-09B]`. [Visual evidence](evidence/frontend/cp09-polish/)

## CP-09C through CP-09E update

| Task | Status | Evidence or blocker |
|---|---|---|
| CP-09C startup and regression isolation | VERIFIED | Windows startup, separate Vite preflight and 27 backend tests. Implementation commit carries `[CP-09C]`. |
| CP-09C live authentication | BLOCKED | Verified email sender, QA password entry and mailbox confirmation, OAuth consent and browser CAPTCHA. |
| CP-09D currency | TODO | Campaign and creator price schemas carry numeric amounts without currency. A display preference currently substitutes the symbol. Define currency semantics for historical creator prices before allowing cross-currency comparisons. |
| CP-09D live AI and ingest | BLOCKED | Model availability and authorized inference and ingestion allowance. |
| CP-09E release acceptance | BLOCKED | Live journey and production Docker daemon unavailable. |

## Latest CP-09 gate outcomes

CP-09C real send is `FAILED` for the configured sender and `BLOCKED` for further attempts pending an authorized alternative. CP-09E Docker build and local smoke are `VERIFIED`. Complete release acceptance remains `BLOCKED` by the live QA journey, provider consent and CP-09D. Repository search found Gemini configuration fields but no runtime Gemini discovery adapter in the current Python application. CP-09D requires an adapter and an authorized model in addition to the currency work. [Release readiness](RELEASE_READINESS.md)

## CP-09C Gmail acceptance · 2026-12-06

CP-09C Gmail SMTP authentication and email verification are VERIFIED. Password recovery email send is VERIFIED at the SMTP boundary. Reset completion, session persistence, Remember Me, invalid password, profile and logout are IN_PROGRESS. Gemini model selection and runtime integration stay open.

CP-09C recovery receipt, reset and Remember Me login are verified by owner confirmation and database evidence. Remaining interactive browser and OAuth checks keep the checkpoint open.

## CP-10A · 2026-12-06

CP-10A inventory, endpoint matrix and provider metadata verified. Browser session evidence tracked separately. CP-10B five campaigns pending meaningful matching and an explicit inference decision. CP-10C saved update and currency model changes required. CP-10D full suite and CP-10E release acceptance pending.

## CP-10 follow-up · 2026-12-06

Additive Chroma repair and vector coverage are VERIFIED. One direct Gemini generation is VERIFIED, with incomplete-audience extraction still a quality defect and the live app adapter still missing. The incomplete-draft browser regression passed. CP-10B persisted campaigns and CP-10C currency and saved editing remain open.

## CP-10 local application checkpoint

**Verified** Gemini campaign extraction, additive currency and platform migration, saved edit ownership and revision behavior, five real customer journeys, and CSV agreement. **Open** matching relevance and catalogue coverage, production readiness gates, deferred OAuth and remaining browser/control coverage. See [test report](TEST_REPORT.md).

## CP-11 matching and metric checkpoint

**VERIFIED** CP-11 engagement math, ownership and currency regression, topical qualification and comparative ranking. **IN_PROGRESS** populated CP-11 browser, control and accessibility evidence.

## CP-11 browser and release checkpoint

**VERIFIED** CP-11 isolated browser controls, analytics and CSV reconciliation, responsive checks, and sampled contrast. **BLOCKED** populated CP-11 rematch and full browser acceptance pending QA sign-in. Firefox and WebKit were unavailable.


---

## V2 SaaS Intelligence Upgrade Roadmap (`CP-11`–`CP-17`)

| Task ID | Phase | Description | Priority | Status | Evidence |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `V2-RES-01` | Research | Local offline V2 matching benchmark (`104` labeled profiles, dev + held-out, dense/BM25/RRF/MMR/cross-encoder) & `pgvector` Docker benchmark (`500` & `5,000` vectors + `pg_dump`/`pg_restore`) | High | `VERIFIED` (locally) | `docs/evidence/v2/{matching,pgvector}.json`, `scripts/benchmark_{matching,pgvector}_v2.py` |
| `V2-RES-02` | Research | Author all 6 V2 architecture, matching, data audit, feature roadmap, free-tier feasibility & acceptance criteria docs | High | `IMPLEMENTED` (`AWAITING_EXTERNAL_REVIEW`) | `docs/V2_{ARCHITECTURE,MATCHING_RESEARCH,DATA_SOURCE_AUDIT,FEATURE_ROADMAP,FREE_TIER_FEASIBILITY,ACCEPTANCE_CRITERIA}.md` |
| `CP11-V2` | CP-11 | Implement weighted hybrid retrieval (FTS + dense RRF), Relevance vs Data Confidence separation, MMR & Pareto shortlist optimizer | High | `TODO` | Gated on V2 research review |
| `CP12-V2` | CP-12 | Provider-neutral ingestion pipeline, YouTube 3-unit recent-video engagement, UTF-8 normalizer, 30-day TTL & 50-profile authorized pilot | High | `TODO` | Gated on provider compliance approval |
| `CP13-V2` | CP-13 | Persistent shortlists, creator comparison, feedback loop, rate-card management, reports, creator onboarding, org workspaces & admin dashboard | High | `TODO` | Gated on CP-11/CP-12 |
| `CP14-V2` | CP-14 | Benchmark quantized ONNX INT8 CPU MiniLM (`<= 300 MiB` RSS) & reversible `pgvector` migration evaluation | High | `TODO` | Non-destructive evaluation only |
| `CP15-V2` | CP-15 | Private same-origin staging setup on company-authorized Railway plan (no Vercel Hobby commercial use) + security blocker closure | High | `BLOCKED` | Awaits company accounts & credential rotation |
| `CP16-V2` | CP-16 | Controlled expansion to `500` validated creators (`100` x 5 niches) preserving `legacy_221` separately | Medium | `BLOCKED` | Awaits CP-12 pilot & cost/compliance approval |
| `CP17-V2` | CP-17 | Final 5-domain real-world acceptance comparing before/after quality, workflows, isolation & CI | High | `TODO` | Final release gate |

## V2 Implementation Foundations (`CP-11C`, `CP-14A`, `CP-14B`, `CP-12A`, `CP-13A`)

| Task ID | Scope | Status | Verification Evidence |
| :--- | :--- | :--- | :--- |
| `CP-11C` | Corrected 10-brief held-out benchmark, relevance vs. data_confidence separation, UTF-8 preservation, exact shortlist optimizer, feature flags | `VERIFIED` | `docs/evidence/v2/matching.json`, `docs/V2_MATCHING_IMPLEMENTATION.md`, `46/46` pytest |
| `CP-14A` | Isolated Linux Docker ONNX benchmark (PyTorch FP32 vs ONNX FP32 vs ONNX INT8) | `VERIFIED` | `docs/evidence/v2/onnx_benchmark.json`, `docs/V2_ONNX_BENCHMARK.md` (ONNX FP32 verified; naive INT8 rejected) |
| `CP-14B` | Reversible `VectorRepository` (`chroma` \| `pgvector`) + isolated Docker `pgvector` prototype verification | `VERIFIED` | `docs/evidence/v2/pgvector_prototype.json`, `docs/V2_PGVECTOR_PROTOTYPE.md` (`100%` shadow parity) |
| `CP-12A` | Provider-neutral ingestion interfaces, UTF-8 NFKC normalizer, dedup, YouTube 30-day TTL, compliance & quota ledger | `VERIFIED` | `app/services/ingestion_v2/`, `docs/V2_DATA_PIPELINE_IMPLEMENTATION.md`, `tests/test_v2_foundations.py` |
| `CP-13A` | Persistent campaign shortlists, creator comparison, recommendation feedback API with `owner_id` isolation | `VERIFIED` | `app/routers/shortlists.py`, `alembic/versions/e5f6a7b8c9d0_cp11c_cp13a_v2_foundations.py`, `tests/test_v2_foundations.py` |

## V2 Integration & SaaS Expansion (`CP-14C`, `CP-14D`, `CP-11D`, `CP-12B`, `CP-13B`)

| Task ID | Scope | Status | Verification Evidence |
| :--- | :--- | :--- | :--- |
| `CP-14C` | ONNX FP32 FastAPI runtime abstraction, verified artifacts, `Dockerfile.lightweight`, full-app memory/latency benchmark | `VERIFIED` | `docs/V2_RUNTIME_INTEGRATION.md`, `docs/evidence/v2/lightweight_app_benchmark.json` (`281.07 MiB` peak, `42.25 ms` warm p50, `0` vulns) |
| `CP-14D` | Reversible `pgvector` migration (`f6a7b8c9d0e1`), lazy ChromaDB, full `vector_sync` + readiness routing, 221-creator staging parity | `VERIFIED` | `docs/V2_VECTOR_MIGRATION.md`, `docs/evidence/v2/lightweight_app_benchmark.json` (`221/221`, `0` orphans, `1.0000` top-10 parity) |
| `CP-11D` | Public `MatchResultItem` V2 fields, analytics/CSV coverage, real RRF + MMR diversity, bounded shortlist optimizer | `VERIFIED` | `docs/V2_SAAS_WORKFLOWS.md`, `tests/test_v2_integration.py` (`51/51` pytest) |
| `CP-12B` | Fail-closed source registry, atomic PostgreSQL quotas, persisted provenance/batch pipeline, TTL propagation, fixture adapters | `VERIFIED` | `docs/V2_DATA_PIPELINE_ACCEPTANCE.md`, `tests/test_v2_integration.py` |
| `CP-13B` | Hardened shortlist/compare/feedback API + customer-facing Lavender Glass shortlist, notes, feedback & 2–4 creator comparison UI | `VERIFIED` | `docs/V2_SAAS_WORKFLOWS.md`, `docs/evidence/v2/browser_workflows.json`, `docs/evidence/v2/screenshots/*.png` (`12/12` viewports `0 px` overflow) |

## CP-15 Release Engineering & Pre-Production (`CP-15A`–`CP-15J`)

| Task ID | Scope | Status | Evidence |
| :--- | :--- | :--- | :--- |
| `CP-15A` | Branch inventory & release strategy (`production/pre-production-testing`) | `VERIFIED` | `docs/operations/RELEASE_READINESS.md` |
| `CP-15B` | Repository cleanup (`engineering/`, `docs/`), `.gitignore`, `repo_hygiene.py` | `VERIFIED` | Commit `0fd1b19`, `REPO_HYGIENE_OK (0 violations)`, `51/51` pytest |
| `CP-15C` | Reproducible 3-stage `Dockerfile.lightweight` (SPA + SHA-256 pinned ONNX FP32 + slim runtime) | `VERIFIED` | `engineering/deployment/Dockerfile.lightweight`, `model_artifacts/.../manifest.json` |
| `CP-15D` | Dedicated `lightweight-onnx-pgvector` GitHub Actions job + hygiene gate | `VERIFIED` | `.github/workflows/ci.yml` |
| `CP-15E/I` | Security readiness matrix & Railway vs Vercel hosting feasibility | `VERIFIED` | `docs/operations/RELEASE_READINESS.md` |
| `CP-15F/G/H` | Reusable synthetic generator (`50–5,000`) & local scale + failure benchmark | `VERIFIED` | `docs/evidence/v2/scale_and_failure_benchmark.json` |
| `CP-15J` | Promote the CI-verified candidate to the release branch | `VERIFIED` | Authorized fast-forward to `6e43535` confirmed on GitHub. Hosted security remains a deployment gate. |
| `CP-15K/L` | Private Render and Supabase staging, same-origin wake and cloud acceptance | `BLOCKED` | Draft Blueprint prepared. The migration runner, runtime pooler credentials and staging authentication services are pending. |

## CP-15 Free-tier staging follow-up

| Task ID | Scope | Status | Evidence |
| :--- | :--- | :--- | :--- |
| `CP-15M` | Verify CI for reviewed `0d40d37` | `VERIFIED` | All four jobs passed in [run 47673871275](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47673871275). |
| `CP-15N` | Local staging security and separate runtime and migration roles | `VERIFIED` | Staging access gate verified locally. Real PostgreSQL TLS accepted the trusted hostname and rejected wrong hostname and unknown CA. Hosted ingress and Supavisor checks pending under `CP-15K/L`. |
| `CP-15O` | Bounded cache, memory, SQL and focused 50/500 benchmark | `VERIFIED` | 319.65 MiB cgroup peak, zero OOM, 10 SQL calls per repeated request, relevant required-platform results, catalogue replacement and restart persistence. Latency targets missed. |
| `CP-15P` | Private hosted deployment and quotas | `BLOCKED` | Existing Render service `srv-dcaq0n2vcj2c73ari3o0` awaits `/etc/secrets/supabase-ca.pem` and 11 `sync: false` secret variables plus interactive Render/Supabase OAuth consent in Antigravity MCP UI. |
| `CP-15Q` | First same-origin wake, reconnect UX and growing cloud acceptance | `PARTIAL` | Cold-start wake/reconnect UX (`client.ts`, `App.tsx`, `Creators.tsx`), `init_supabase_staging.py`, multi-provider HTTPS email (`CP-15S`), `50->500` synthetic loader (`CP-15V` rehearsal), `CP-15X` ONNX FP32 challenger eval, and `CP-16` pilot CLI (`60/60` pytest) are `VERIFIED` locally/rehearsal; live hosted cloud runs remain `BLOCKED` on operator Supabase/Render credentials. |
| `CP-15R` | Turnkey Supabase initializer & deferred fail-closed CA startup check | `VERIFIED` (PG17 rehearsal) | `engineering/deployment/init_supabase_staging.py`, `app/database.py`, `app/config.py`, `alembic/env.py`; verified `18/18` tables, RLS enabled, `anon` blocked, runtime DDL blocked (`docs/evidence/v2/supabase_init_rehearsal.json`). Live Supabase run awaits `MIGRATION_DATABASE_URL`. |
| `CP-15S` | Multi-provider HTTPS transactional email adapter | `VERIFIED` (locally) | `build_https_email_request` supports Resend, Postmark, Brevo, SendGrid with outbox body scrubbing (`tests/test_cp15_staging_and_pilot.py`). Live email send blocked on verified staging sender domain/key. |
| `CP-15V` | Progressive 50->500 synthetic staging loader | `VERIFIED` (PG17 rehearsal) | `engineering/validation/load_staging_synthetic_catalogue.py` (`docs/evidence/v2/synthetic_scale_acceptance_50_500.json`: `100%` ONNX vector coverage, `1.0` compliance, `2.6641 MiB` table). |
| `CP-15X` | Controlled champion (`cp11_default`) vs challenger eval (`ONNX FP32`) | `VERIFIED` (locally) | `engineering/benchmarks/benchmark_matching_cp15x.py` (`docs/evidence/v2/matching_cp15x.json`): `adaptive_qualified` improved held-out NDCG@10 `0.586 -> 0.614` cleanly gated behind `MATCHING_ALGORITHM`. |
| `CP-15Z` | Cold-start reconnection UX & `/match` deduplication | `VERIFIED` (Chromium E2E) | `App.tsx` wake/reconnect overlay + `Creators.tsx` cache & flight guard (`12/12` viewports `0 px` overflow, simulated `503` recovery passed, `0` console/page errors; Firefox/WebKit binaries not installed locally). |
| `CP-16A/B` | Authorized 50-to-500 real creator pilot tooling | `VERIFIED` (locally) | `engineering/utilities/run_authorized_pilot_v2.py` fails closed without `--admin-approval-ref`; idempotent ingestion & TTL purge verified in `60/60` pytest; zero unauthorized scraping run. |
