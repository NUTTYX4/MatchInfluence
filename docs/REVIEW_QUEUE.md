# MatchInfluence V3 — External Review Queue (ChatGPT)

> Dedicated review queue for ChatGPT. No secrets, tokens, or sensitive user data are ever included here.

---

## Checkpoint V2-Research — SaaS Intelligence Upgrade Architecture & Benchmarks (`CP-11`–`CP-17`)

- **Branch:** `production/frontend-experience` (continuing from `ed3c025` CP-11B; accepted functional baseline `9276b96`)
- **Deliverables:** `docs/V2_ARCHITECTURE.md`, `docs/V2_MATCHING_RESEARCH.md`, `docs/V2_DATA_SOURCE_AUDIT.md`, `docs/V2_FEATURE_ROADMAP.md`, `docs/V2_FREE_TIER_FEASIBILITY.md`, `docs/V2_ACCEPTANCE_CRITERIA.md`
- **Reproducible Benchmark Scripts & Evidence:** `scripts/benchmark_matching_v2.py`, `scripts/benchmark_pgvector_v2.py`, `docs/evidence/v2/matching.json`, `docs/evidence/v2/pgvector.json`
- **Guardrails Preserved:** Existing `221`-creator catalogue untouched; user's uncommitted `.env.example` edit preserved; zero scraping, zero paid services, zero destructive migration, zero public deployment.
- **Review Status:** `AWAITING_EXTERNAL_REVIEW`

---

## Checkpoint 08 - Liquid Glass Optical and Motion Refinement (`CP-08`)

- **Branch:** `production/frontend-experience`; starting checkpoint `44304a2`; CI for the starting checkpoint: run `47624102147`.
- **Summary:** translucent multi-layer glass with specular rims and progressive Chromium SVG refraction; one shared spring lens for all segmented controls, the sidebar and the command palette; exit transitions and focus trap for sheet, popover and palette; scroll-edge topbar; expanding quick search; compact mobile metric grid.
- **Evidence:** `docs/evidence/frontend/liquid-glass-refinement/` (7 `.webm`, begin/mid/settled PNGs, `cp08-verification-metrics.json`); script `scripts/verify_liquid_glass_cp08.mjs`.
- **Results:** lint 0/0, build OK, `npm audit` 0, pytest 27/27, 36/36 viewport checks, 0 console errors.
- **Open limits:** Firefox/WebKit not run; composited contrast not measured; no Chrome trace; card-to-detail is a view-transition crossfade; refraction not visually isolated.
- **Review Status:** `AWAITING_FINAL_VISUAL_APPROVAL`

---

## Checkpoint 07 — Serene Logic: Lavender Glass Complete Frontend Redesign & Integration (`CP-07`)

- **Checkpoint Name:** `CP-07: Serene Logic Lavender Glass React Implementation, Live API Integration & 6-Viewport E2E Verification`
- **Branch:** `production/frontend-experience` (synced with verified `production/backend-hardening` @ `9740420be4d7a86b9dec1d6d8dd31d16c268e138`)
- **Summary of Modifications:**
  - **Foundation (`CP-07A`):** Preserved exact Oatmeal Lavender tokens (`#847796`, `#5A4E6B`, `#E6D6FA`, `#FAF9F5`, `#EEE0D5`, `#252833`) in `frontend-ui/src/styles/lavender-glass.css`; built 10 reusable primitives (`GlassSubtle`, `GlassFloating`, `GlassElevated`, `GlassLavenderTint`, `SolidEditorial`, `GlassButton`, `GlassSegmentedControl`, `GlassToolbar`, `GlassPopover`, `GlassSheet`), 18 crisp SVG icons, interactive lavender Hairline illustrations, `CommandPalette`, dev-only `DevShowcase`, floating glass `AppLayout`, and redesigned `Authentication` preserving all hardened auth/OIDC/reCAPTCHA v3 flows.
  - **Core & Supporting Screens (`CP-07B` & `CP-07C`):** Implemented `ShapeABrief` (workspace summary + AI brief extraction + confirmation), `Creators` (YouTube & Instagram only — TikTok removed, Table/Grid switch, filters/sort/pagination, local-only shortlist, `GlassSheet` drawer / mobile bottom sheet), `MyBriefs`, lazy-loaded `Analytics` (lavender Recharts, estimated-metrics badge, formula-safe CSV export), and `Settings` (real `PUT /auth/me`, live Fluid/Reduced motion & Glass/Solid transparency controls).
  - **Verification (`CP-07D`):** `oxlint` `0` warnings/`0` errors; `tsc -b && vite build` passed (`92.25 kB` gz main, `109.71 kB` gz lazy Analytics); `npm audit --omit=dev` `0` vulns; `pytest -v` `27/27` passed; real full-stack headless Chrome CDP E2E passed **36/36** overflow checks (`320×568`–`1920×1080`) and all interactive flows.
- **Visual Evidence (`docs/evidence/frontend/lavender-glass/`):**
  - `01-auth-desktop-1440.png`, `02-auth-mobile-390.png`
  - `03-brief-builder-desktop-1440.png`, `14-brief-builder-mobile-390.png`
  - `04-creators-table-desktop-1440.png`, `05-creators-grid-desktop-1440.png`, `06-creator-drawer-desktop-1440.png`, `07-creator-sheet-mobile-390.png`, `08-creators-mobile-390.png`
  - `09-campaign-history-desktop-1440.png`, `10-analytics-desktop-1440.png`
  - `11-settings-desktop-1440.png`, `12-settings-reduced-solid-1440.png`, `13-command-palette-desktop-1440.png`
- **Design Docs:** `DESIGN.md`, `docs/design/REFERENCE_BOARD.md`, `docs/design/MOTION_SYSTEM.md`, `docs/design/COMPONENT_INVENTORY.md`, `docs/FRONTEND_STATUS.md`
- **GitHub Compare Link:** `https://github.com/NUTTYX4/MatchInfluence/compare/production/backend-hardening...production/frontend-experience`
- **Review Status:** `AWAITING_FINAL_EXTERNAL_REVIEW`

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


## CP-09A · Provider verification · Awaiting independent review

Review the measured check results and provider limitations. [Provider report](PROVIDER_VERIFICATION.md)

## CP-09B · Focused interface polish · Awaiting independent review

Review before/after captures and the motion video for sidebar changes. The browser fixture exercises active-route geometry, keyboard focus and preferences without using a live account. [Evidence](evidence/frontend/cp09-polish/)

## CP-09C · Local startup and email safeguards · Awaiting independent review

Review the startup smoke, fixture regression and scope of legacy email scrubbing. Live authentication remains pending. [Test report](TEST_REPORT.md) · [Release status](RELEASE_READINESS.md)

## CP-09E local gates · Awaiting independent review

Docker and the fixture browser regression passed. Live QA and final acceptance are still open. Review the updated layout evidence and the exact provider distinction. [Test report](TEST_REPORT.md) · [Readiness](RELEASE_READINESS.md)

## CP-09C Gmail acceptance · 2026-12-06

Gmail local transport check is ready for independent review. SMTP 235, one-attempt verification send, receipt confirmation and verified database state were observed. Password recovery send passed at the SMTP boundary. Password reset, browser session and production readiness remain open.

Password reset and new-password login with Remember Me have owner confirmation and database evidence. Browser session and provider tests continue separately.

## CP-10A · 2026-12-06

CP-10A read-only inventory and endpoint matrix ready for independent review. Review the complete Chroma/SQL ID mismatch, unavailable creator prices, absence of saved-campaign updates and provider distinctions. [Inventory](CP10_DATABASE_INVENTORY.md) · [Endpoint matrix](CP10_ENDPOINT_MATRIX.md)

## CP-10 follow-up · 2026-12-06

Review CP-10A follow-up. The 25-candidate topic probes show real catalog availability after additive repair. The direct Gemini probe and fixture browser expose different failure boundaries. Saved editing, persisted currency, production security and full acceptance stay open.

## CP-10 local application checkpoint

The owner reports independent acceptance of CP-10A commits `2537f197` and `26869adf`. CP-10B/C implementation and CP-10 acceptance evidence are submitted for independent review. Review provider fallback and prompt-value provenance, backup and migration evidence, edit ownership and revision tracking, currency comparisons, platform constraints and match quality. [Campaign acceptance](CP10_CAMPAIGN_ACCEPTANCE.md) · [Test report](TEST_REPORT.md)

## CP-11 matching and metric checkpoint

CP-10 five-campaign functionality was independently accepted as reported by the owner. CP-11 relevance and metric changes are ready for separate review. [Evaluation](CP11_MATCHING_EVALUATION.md)

## CP-11 browser and release checkpoint

CP-11A backend and benchmark are published. CP-11B isolated browser evidence is ready for review, and the populated QA browser pass is pending. [Control audit](CP11_CONTROL_AUDIT.md) | [Analytics review](CP11_ANALYTICS_REVIEW.md)

## V2 Foundations Implementation (`CP-11C`, `CP-14A`, `CP-14B`, `CP-12A`, `CP-13A`) · 2026-12-06
- **Status:** `VERIFIED` locally (awaiting GitHub Actions CI + external ChatGPT review).
- **Artifacts for Review:** `docs/V2_MATCHING_IMPLEMENTATION.md`, `docs/V2_ONNX_BENCHMARK.md`, `docs/V2_PGVECTOR_PROTOTYPE.md`, `docs/V2_DATA_PIPELINE_IMPLEMENTATION.md`, `docs/evidence/v2/{matching,onnx_benchmark,pgvector_prototype}.json`, `tests/test_v2_foundations.py`.
- **Open Decisions for Owner:** (1) Approve ONNX Runtime FP32 cutover for next infrastructure checkpoint; (2) Approve PostgreSQL + `pgvector` hosting path; (3) Approve authorized creator data provider onboarding (YouTube Data API v3 / first-party portal).

## V2 Integration & SaaS Expansion Gate (`CP-14C`, `CP-14D`, `CP-11D`, `CP-12B`, `CP-13B`) · 2026-12-06
- **Status:** `VERIFIED` locally (awaiting GitHub Actions CI + external ChatGPT review).
- **Review Artifacts:** `docs/V2_RUNTIME_INTEGRATION.md`, `docs/V2_VECTOR_MIGRATION.md`, `docs/V2_SAAS_WORKFLOWS.md`, `docs/V2_DATA_PIPELINE_ACCEPTANCE.md`, `docs/evidence/v2/lightweight_app_benchmark.json`, `docs/evidence/v2/browser_workflows.json`, `docs/evidence/v2/screenshots/*.png`, `Dockerfile.lightweight`, `requirements-lightweight.txt`.

## CP-15 Free-tier staging follow-up · 2026-12-06

- **Local verification:** 53 pytest tests passed. The cold-file-cache workload peaked at 319.65 MiB with zero OOM events. The private access gate, PostgreSQL hostname/CA validation, required platform, catalogue freshness and restart persistence passed locally. [Evidence](evidence/v2/render_cpu_benchmark.json)
- **Separate review:** A Codex reviewer independently checked the changes. The follow-up tightened session-pooler settings and runtime isolation, asserted actual ranked creator results in the benchmark, and documented proxy behavior as pending live verification. External ChatGPT review of this follow-up is pending.
- **Candidate CI:** All four checks passed for `6e4353580f95d461c75ecc25aefc3a3f6c06aa91`. [Run 47677238547](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47677238547)
- **Open deployment items:** Confirm plan and workspace eligibility, test real ingress and TLS controls, and complete private cloud acceptance. The release SHA stays `e46c1438bb365347765c545473cfdeab18e9499b` pending those gates.

## CP-15 MCP staging preparation · 2026-12-06

- Release now points to CI-verified `6e4353580f95d461c75ecc25aefc3a3f6c06aa91`. The first Render sync was planned at the same SHA, with automatic sync disabled. [Render plan](https://dashboard.render.com/blueprint/exs-dcapsac0916s73d2ump0/sync/exe-dcapsas0916s73d2uo40)
- PostgreSQL 17 with pgvector 0.8.2 passed disposable Alembic verification. Hosted migration and deployment await authorized secrets, Data API and network controls, and live verification. No application URL or cloud acceptance results yet.
- The first Render sync provisioned one service but failed during PostgreSQL CA loading. Use the existing service for recovery. Company review should confirm historical credential rotation and decide whether public repository visibility is intentional before broader access. [Security backlog](security/SECURITY.md)

## CP-15 Takeover, Staging Hardening, Matching Evaluation & Pilot Readiness (`CP-15R`–`CP-16`) · Awaiting External Review · 2026-12-06

- **Status:** `VERIFIED` locally & via PG 17.10 + `pgvector 0.8.2` disposable rehearsal + remote 4-job CI ([Dev CI `47684712143`](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47684712143) & [Release CI `47685290169`](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47685290169) on promoted candidate `9752b426698c57a82b09da86d5611fd143046784`, awaiting hosted Supabase/Render administrator credentials & external ChatGPT review).
- **Review Artifacts:**
  - `engineering/deployment/init_supabase_staging.py` + `docs/evidence/v2/supabase_init_rehearsal.json`
  - `engineering/validation/load_staging_synthetic_catalogue.py` + `docs/evidence/v2/synthetic_scale_acceptance_50_500.json`
  - `engineering/benchmarks/benchmark_matching_cp15x.py` + `docs/evidence/v2/matching_cp15x.json`
  - `app/{config,database}.py`, `alembic/env.py`, `app/services/{email_service,relevance,matching}.py`, `engineering/utilities/run_authorized_pilot_v2.py`
  - `frontend-ui/src/{App.tsx,api/client.ts,pages/Creators.tsx}` + `docs/evidence/v2/browser_workflows.json`
  - `tests/test_cp15_staging_and_pilot.py` (`60/60` pytest passed)
- **Explicit Cloud Blockers:** Live Render/Supabase OAuth consent in Antigravity MCP UI, hosted Supabase `MIGRATION_DATABASE_URL` run, `/etc/secrets/supabase-ca.pem` + 11 `sync: false` Render secrets, and public GitHub repository visibility decision.
