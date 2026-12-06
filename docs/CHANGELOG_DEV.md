# MatchInfluence V3 — Development Changelog

## 2026-12-06 — `production/backend-hardening`
- `[INIT-01]` Verified environment, installed 28 project-level skills under `.agents/skills/`, verified `main` (`b2c605d`) baseline.
- `[INIT-02]` Completed full repository audit, redacted secret scan, and persistent continuity docs (`8a42bbb`).
- `[DB-01]` Fixed `app/config.py` env precedence (`OS env > .env`), added production fail-fast startup validation, managed Postgres SSL/pooling, `SQL_ECHO=False`, lazy ChromaDB init, separated local DB bootstrap.
- `[DB-02]` Added Alembic migration `9f4c2a1b8e30` (`user_sessions`, `auth_tokens`, `oauth_identities`, platform-scoped creator identities, `match_runs`, `vector_sync_outbox`, `ingestion_jobs`, indexes); verified fresh upgrade, downgrade, and existing-schema upgrade.
- `[DB-03]` Implemented lazy `AIEngine` with strict 384-dim non-zero embedding validation, recoverable Postgres-to-Chroma outbox (`reconcile` / `rebuild`), concurrency-safe upserts, and price preservation on refresh.
- `[AUTH-01]` Implemented Argon2id hashing with transparent legacy bcrypt rehash, consistent 10+ char password policy, hashed single-use expiring recovery & verification tokens, generic anti-enumeration responses, and SMTP transactional email service.
- `[AUTH-02]` Implemented server-side sessions, 15m access JWT, refresh rotation with reuse family revocation, logout/password-reset revocation, remember-me (30d), double-submit CSRF, sliding-window rate limiting, strict explicit CORS, security headers, and server-side reCAPTCHA verification.
- `[AUTH-03]` Fixed Google SSO using OIDC Authorization Code + PKCE + state + nonce + RS256 ID-token verification; removed `dev_` bypass.
- `[AUTH-04]` Removed Apple SSO and `react-apple-signin-auth` completely; implemented Microsoft Entra ID OIDC with configurable tenant/account-type enforcement.
- `[AUTH-05]` Enforced owner-scoped authorization across campaigns/matches/analytics; protected `/influencers/ingest` with `X-Internal-API-Key` or admin role; added pagination to `/influencers` and `/campaigns`.
- `[AUTH-06]` Updated frontend auth compatibility (`/auth/me` session restore, removed fake Guest fallback & Apple UI, added single-flight refresh mutex, CSRF header, logout, remember-me, Microsoft SSO button, removed unsupported `95%` claim).
- `[AI-01]`–`[AI-03]` Fixed deterministic scoring/matching math (budget/reach evaluation, explicit missing pricing & YouTube engagement, bounded cosine similarity), added `MatchRun` idempotency and deduplicated analytics, hardened LLM services with bounded concurrency/timeouts/retries/validation, and enforced confirmation on `/campaigns/generate`.
- `[JOB-01]` Replaced unbounded crawlers with disabled-by-default bounded batch ingestion (`app/services/batch_ingestion.py`) with PostgreSQL advisory lock, stale-first refresh, and per-run/daily/monthly caps.
- `[DEP-01]`–`[DEP-02]` Added multi-stage `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `railway.toml`, `vercel.json`, pinned `requirements.txt`, sanitized `.env.example`, `scripts/start.sh`, `/health/live`, `/health/ready`, structured JSON logging, SPA static serving, and `.github/workflows/ci.yml`; removed `keep_alive_loop`.
- `[TEST-01]`–`[REV-01]` Built and ran 14-test isolated PostgreSQL `pytest` suite (14/14 PASS), verified frontend lint/build and live startup/health probes, completed Phase 9 Antigravity self-review, and reached the Backend Approval Gate.


## CP-08 (2026-12-06)
- Liquid Glass optical refinement, shared spring lens, exit transitions, mobile density, reproducible Playwright motion suite and `scripts/seed_e2e_creators.py` (refuses to run in production).

## CP-09A · 2026-12-06

Recorded local service readiness and observed responses for all eight external integrations.

## CP-09B focused polish

Removed the sidebar's decorative leading stripe, preserved the lens and keyboard focus, fixed spring measurement across route selection and container boundaries, and simplified navigation and authentication copy.

## CP-09C local startup

Added a read-only Windows startup preflight and same-origin build launcher, documented Vite mode, isolated test authentication settings, and kept newly issued verification and recovery email bodies out of the outbox. The retry worker now scrubs expired legacy authentication bodies before selecting work.

## CP-09 local gates follow-up

Removed a delayed sidebar refresh that could interrupt an ongoing route transition, clarified estimated cost-per-engagement and reporting currency copy, and excluded nested local env files from the Docker context. Verified the local production image and recorded one unsuccessful live email attempt.

## CP-09C Gmail acceptance · 2026-12-06

Configured local Gmail sender alignment and recorded live STARTTLS, verification and recovery-mail evidence. Kept the HTTPS transactional email adapter available for production.

Recorded confirmed inbox receipt and password recovery, successful reset and Remember Me login, and a fresh passing backend regression.

## CP-10A · 2026-12-06

Added CP-10 read-only creator inventory, running OpenAPI test matrix, interactive browser session verification, UX findings and five-campaign acceptance tracker.

## CP-10 follow-up · 2026-12-06

Backed up the populated stores, indexed 221 existing creator records with the cached model, verified candidate coverage, and fixed prefilled campaign values and confirmation handling.

## CP-10 local application checkpoint

Integrated opt-in Gemini structured extraction, persisted explicit campaign currency and platform intent, added saved campaign edits with revision-scoped matches, and refined analytics with creator coverage and history.

## CP-11 matching and metric checkpoint

Added relevance qualification and deterministic explanations, plus sampled engagement calculations. Historic sample sizes stay unknown and views are excluded from CPE.

## CP-11 browser and release checkpoint

Refined creator discovery, mobile drawer surfaces, chart coverage and CSV checks. Fixed search reset after reload and chart-tooltip overflow during resize.


## V2 SaaS Intelligence Research Checkpoint (`2026-12-06`)
- Added `docs/V2_ARCHITECTURE.md`, `docs/V2_MATCHING_RESEARCH.md`, `docs/V2_DATA_SOURCE_AUDIT.md`, `docs/V2_FEATURE_ROADMAP.md`, `docs/V2_FREE_TIER_FEASIBILITY.md`, `docs/V2_ACCEPTANCE_CRITERIA.md`, benchmark scripts `scripts/benchmark_{matching,pgvector}_v2.py`, and evidence `docs/evidence/v2/{matching,pgvector}.json`.

## 2026-12-06 — V2 Foundations (`CP-11C`, `CP-14A`, `CP-14B`, `CP-12A`, `CP-13A`)
- Implemented `CP-11C` corrected 10-brief matching benchmark, `relevance_score` vs. `data_confidence` separation, UTF-8 NFKC `_safe_str()`, exact integer minor-unit `shortlist_optimizer.py`, and `MATCHING_ALGORITHM` / `VECTOR_BACKEND` feature flags (`alembic/versions/e5f6a7b8c9d0_cp11c_cp13a_v2_foundations.py`).
- Executed `CP-14A` isolated Linux Docker ONNX benchmark (`scripts/benchmark_onnx_v2.py` -> `docs/evidence/v2/onnx_benchmark.json`), verifying ONNX FP32 (`251.24 MiB` peak, `1.000000` parity) and rejecting naive dynamic INT8 (`0.9687` < `0.98`).
- Implemented `CP-14B` reversible `VectorRepository` (`ChromaVectorRepository` + `PgVectorRepository`) and verified on disposable Docker `pgvector/pgvector:0.8.1-pg16` (`100%` shadow parity, `pg_dump`/`pg_restore` MD5 match, zero orphans).
- Implemented `CP-12A` provider-neutral ingestion interfaces, normalizer, deduplication, compliance/TTL enforcement, and quota ledger (`app/services/ingestion_v2/`).
- Implemented `CP-13A` persistent campaign shortlists, creator comparison, and recommendation feedback API (`app/routers/shortlists.py`) with cross-user isolation tests (`46/46` pytest passed).

## 2026-12-06 — V2 Integration & SaaS Expansion (`CP-14C`, `CP-14D`, `CP-11D`, `CP-12B`, `CP-13B`)
- Integrated ONNX Runtime FP32 embedding backend (`EMBEDDING_BACKEND=onnx|torch`) with SHA-256 verified artifacts, Apache-2.0 attribution, and `Dockerfile.lightweight` + `requirements-lightweight.txt` (`0` `pip-audit` vulnerabilities, `281.07 MiB` full FastAPI container peak under 4x concurrent `/match`).
- Completed full `pgvector` lifecycle (`f6a7b8c9d0e1`, lazy ChromaDB, `vector_sync` + `/health/ready` routing, dual-query parity) and verified 221-creator staging copy (`1.0000` top-10 parity, `0` orphans, backup/restore MD5 parity).
- Exposed V2 relevance/confidence fields across `/match`, `/analytics`, frontend types, and CSV export; implemented real independent RRF and embedding-based MMR diversity selection; hardened bounded shortlist optimizer.
- Built fail-closed `AUTHORIZED_SOURCE_REGISTRY`, atomic PostgreSQL `PersistentQuotaService`, `PersistedIngestionPipeline` with TTL expiration propagation, and mocked YouTube/Instagram/First-Party fixture adapters.
- Hardened shortlist/comparison/feedback APIs and shipped Serene Logic: Lavender Glass persistent shortlist, notes/clear, feedback, 2–4 creator comparison sheet, and Analytics data coverage UI (`51/51` pytest, `12/12` responsive viewports `0 px` overflow).

## 2026-12-06 — CP-15A..J Release Engineering, Reproducible Lightweight Build & Scale Testing
- Reorganized repository into `engineering/` and `docs/` subdirectories (`0fd1b19`) with `repo_hygiene.py` CI gate.
- Upgraded `engineering/deployment/Dockerfile.lightweight` to a 3-stage clean-checkout build (Node 22 SPA + pinned HF ONNX FP32 SHA-256 verification + slim Python 3.11 runtime) and added dedicated `lightweight-onnx-pgvector` CI job.
- Built deterministic synthetic catalogue generator (`50–5,000`) and verified scale & controlled failure modes (`docs/evidence/v2/scale_and_failure_benchmark.json`).

## 2026-12-06 — Render + Supabase Compatibility Hardening & 0.1 CPU Benchmark
- Added `DATABASE_SEARCH_PATH=public,extensions`, `DATABASE_STATEMENT_CACHE_SIZE`, `DB_POOL_RECYCLE_SECONDS`, and `MIGRATION_DATABASE_URL` in `app/config.py`, `app/database.py`, and `alembic/env.py`.
- Added `engineering/deployment/render.yaml` (reusing `engineering/deployment/Dockerfile.lightweight`, preserving `railway.toml`).
- Benchmarked complete lightweight FastAPI + ONNX FP32 + `pgvector` app at `0.1 CPU / 512 MB` vs `1.0 CPU / 512 MB` across `50–500` synthetic creators (`docs/evidence/v2/render_cpu_benchmark.json`) and consolidated hosting comparison in `docs/operations/DEPLOYMENT.md`.

## 2026-12-06 — Free-tier staging follow-up

- Bound ONNX and password hashing together in the one-worker lightweight image. Retained Argon2id defaults, disabled ONNX memory arenas for the lightweight image and advised Linux to reclaim clean model pages after load.
- Added versioned campaign embedding and explanation caches with tenant-scoped keys. Fresh runs query the current catalogue. Removed redundant auth and match reads, skipped the warm pgvector count and batched match-result inserts.
- Enforced verified TLS, required reCAPTCHA, gated the staging SPA and API, separated migration credentials and disabled staging auto-deploy, inference and background ingestion.
- Updated the existing Render benchmark with offline ONNX creator vectors, cgroup and process attribution, SQL counts, catalogue change, edit/rematch, four simultaneous campaigns and restart checks.
- Confirmed four green candidate CI jobs for `6e43535` and recorded the provider account access blockers. [Run 47677238547](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47677238547)

## 2026-12-06 — MCP staging preparation

- Promoted the exact CI-tested release SHA. Prepared one unapproved Render Blueprint and validated Alembic against PostgreSQL 17 with pgvector 0.8.2 in a disposable database. Inspected the target Sydney project through the read-only MCP connection.
- Recorded the existing Free service and failed first sync. Verified green release-branch CI and identified the missing CA file and staging credential prerequisites for a controlled retry.

## 2026-12-06 — CP-15 Takeover, Staging Initializer, Multi-Provider Email, Wake UX & CP-15X/CP-16 Tooling

- Deferred missing `DATABASE_SSL_ROOT_CERT` `FileNotFoundError` at import time in `app/database.py` (while staying fail-closed with empty CAs) and added explicit CA path validation in `Settings.validate_production_startup()` and `alembic/env.py`.
- Extended `app/services/email_service.py` with `build_https_email_request()` and `EMAIL_API_PROVIDER` supporting Resend, Postmark, Brevo, and SendGrid payloads while preserving `EmailOutbox` scrubbing.
- Added `engineering/deployment/init_supabase_staging.py` (`extensions.vector`, Alembic `f6a7b8c9d0e1`, 18-table RLS, `PUBLIC`/`anon`/`authenticated` revocation, least-privilege runtime grants/checks) and `engineering/validation/load_staging_synthetic_catalogue.py` (`50 -> 500` synthetic ONNX FP32 stages).
- Added `adaptive_profile_relevance` and opt-in `adaptive_qualified` / `fts_dense_rrf` challengers in `app/services/{relevance,matching}.py` (preserving `cp11_default` unchanged and default) and benchmarked all 9+ modes via `engineering/benchmarks/benchmark_matching_cp15x.py`.
- Added cold-start wake notice, transient `502`/`503`/`504` session-preserving reconnection UI (`frontend-ui/src/{api/client.ts,App.tsx}`), and single-flight `sessionMatchCache` deduplication (`Creators.tsx`), plus fail-closed pilot CLI `engineering/utilities/run_authorized_pilot_v2.py` and `tests/test_cp15_staging_and_pilot.py`.
