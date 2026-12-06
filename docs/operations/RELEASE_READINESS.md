# CP-09 release readiness

External review and local release acceptance remain open. The current scope is local verification before any Railway staging work.

| Area | Evidence status |
|---|---|
| Provider configuration and connectivity | Documented per integration. YouTube live functionality passed. Apify metadata access passed. |
| Sidebar and Settings polish | Implemented and fixture-browser tested. Independent review pending. |
| Windows startup | Same-origin and Vite preflight tested. Real customer account tests pending. |
| Live transactional delivery and OAuth/CAPTCHA | QA account exists and is unverified. Resend rejected one app resend with HTTP 403. Sender authorization, mailbox confirmations and consent pending. |
| Live campaign and creator ingestion | Configured model availability, QA session and approved batch allowance pending. |
| Docker and production smoke | Local Linux production image built. Disposable PostgreSQL migration, readiness, SPA, auth configuration and graceful shutdown passed. |

The CP-08 regression rerun passed 36 viewport checks and recorded zero console errors. Targeted CP-09 sidebar tests passed under installed Chrome. Playwright Firefox and WebKit binaries were unavailable. The Python audit skipped the CPU-specific Torch wheel and applied the documented ChromaDB exceptions.

INR support remains open. The campaign and creator schemas store numeric monetary amounts without currency metadata. Changing the reporting symbol does not establish comparable amounts. A live INR comparison and analytics export require persisted currency and a decision on historic creator pricing units.

Production blockers include historical credential rotation, ChromaDB advisory exception review, trusted proxy configuration, recovery token storage and expiry, provider billing and quota enforcement, production sender domain, OAuth callbacks and CAPTCHA settings, and Railway staging validation. [Security backlog](SECURITY.md) · [Local test plan](LOCAL_TEST_PLAN.md)

## CP-09C Gmail acceptance · 2026-12-06

Gmail local authentication and real verification passed. The QA account remains the existing account, now verified. Recovery email SMTP acceptance passed. Inbox confirmation, reset and browser session acceptance remain pending. The local Gmail adapter does not change the verified-domain requirement for production Resend.

Recovery receipt, password reset and new-password login with Remember Me are confirmed. Session persistence, logout, invalid-password behavior and OAuth require their acceptance evidence.

## CP-10A · 2026-12-06

CP-10 inventoried 221 existing creators but Chroma contains 15 unmatched vector IDs and zero matching UUIDs. The current application cannot return real creator matches from that index. No creator records have known prices. Persistent campaign currency and saved editing are required before acceptance. The requested five-campaign journey is pending. Microsoft OAuth deferred and Google consent unverified. Existing release security blockers remain open.

## CP-10 follow-up · 2026-12-06

The initial Chroma mismatch is repaired. The configured vector store now has all 221 creator IDs plus the 15 preserved orphan IDs. Existing creator prices remain unavailable. Full app inference, INR persistence and saved editing are still open, and no five-campaign end-to-end outcome is claimed.

## CP-10 local application checkpoint

**External review and production release gates remain open.** Five Chrome customer journeys passed locally. Match relevance is inconsistent on some topics. Creator pricing and verified geography are unavailable. Production blockers remain credential rotation, ChromaDB security exception approval, trusted-proxy configuration, recovery lifecycle safeguards, provider quota enforcement, the verified Resend sender domain, production OAuth and CAPTCHA configuration, and Railway staging verification. Google consent remains unverified and Microsoft OAuth is deferred. See [test coverage](TEST_REPORT.md) and [campaign outcomes](CP10_CAMPAIGN_ACCEPTANCE.md).

## CP-11 browser and release checkpoint

**Production release remains open.** Local CP-11 benchmark and isolated Chrome controls are verified. Populated CP-11 browser acceptance awaits QA sign-in. Catalogue coverage, pricing, geography, cross-browser evidence and the prior production security gates remain open. Google OAuth consent is unverified and Microsoft OAuth remains deferred. [Matching evaluation](CP11_MATCHING_EVALUATION.md) | [Control audit](CP11_CONTROL_AUDIT.md)

---

## CP-15 Release Engineering, Pre-Production & Scale Readiness (`2026-12-06`)

### 1. Branch Inventory (`CP-15A`)

| Branch | Latest Commit | Role / Status | Recommendation |
| :--- | :--- | :--- | :--- |
| `production/frontend-experience` | active dev HEAD | Primary V2 development & experimentation branch | **Keep (Active Dev)** |
| `production/pre-production-testing` | promoted from verified CI HEAD | Dedicated pre-production release candidate & Railway staging branch | **Keep (Release Candidate)** |
| `main` | `b2c605d` | Production release branch (protected; do NOT merge yet) | **Keep (Production Only)** |
| `production/backend-hardening` | `9740420` | Approved CP-06 backend baseline (merged into `production/frontend-experience`) | **Keep as rollback reference** |
| `origin/demo-v3-stable` | `31d3ccb` | Historical V3 demo baseline | **Archive candidate** (owner approval required) |
| `origin/debug/engine-hardening` | `ce17880` (local `9f22101` +1) | Historical hardening branch | **Archive candidate** (inspect local `9f22101` before deletion) |
| `origin/backend/ready` | `67cb78c` | Pre-hardening V3 checkpoint | **Archive candidate** |
| `origin/feature/*` (`data-scraper`, `frontend-ui`, `magic-search`, `secure-authentication`) | `8df162c`, `1c047cf`, `1f6cc51`, `93b64d0` | Superseded V1/V3 feature branches (`0` open PRs) | **Archive candidates** (not deleted automatically) |

### 2. Reproducible Multi-Stage Lightweight Build (`CP-15C` & `CP-15D`)
- `engineering/deployment/Dockerfile.lightweight` builds from a fresh Git checkout in 3 stages:
  1. `node:22-alpine` (`npm ci && npm run build`)
  2. `python:3.11-slim` model fetcher downloading `onnx/model.onnx` + tokenizer from pinned HF revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` and verifying exact SHA-256 checksums (`model_artifacts/all-MiniLM-L6-v2-onnx/manifest.json`, Apache-2.0)
  3. `python:3.11-slim` runtime installing only `requirements-lightweight.txt` (`0` `pip-audit` vulnerabilities, `0` waivers, non-root `appuser`, `$PORT`, `UVICORN_WORKERS=1`, zero PyTorch/transformers/ChromaDB).
- Dedicated `lightweight-onnx-pgvector` GitHub Actions job verifies clean checkout build, zero legacy ML packages, zero-waiver `pip-audit`, Alembic + `pgvector`, `/health/ready`, React SPA, auth, ONNX FP32 `/match`, persistent `/shortlist`, container restart, and `pg_dump`/`pg_restore`.

### 3. Synthetic Scale & Controlled Failure Results (`CP-15F` / `CP-15H`)
Measured in `docs/evidence/v2/scale_and_failure_benchmark.json` on disposable `pgvector/pgvector:0.8.1-pg16` (`--cpus=1 --memory=512m`):
- `N=50`: dense p95 `0.835 ms`, FTS p95 `0.878 ms`, table `0.164 MiB`
- `N=100`: dense p95 `1.008 ms`, FTS p95 `0.796 ms`, table `0.266 MiB`
- `N=250`: dense p95 `0.894 ms`, FTS p95 `0.760 ms`, table `0.562 MiB`
- `N=500`: dense p95 `1.130 ms`, FTS p95 `0.678 ms`, table `1.055 MiB`
- `N=1,000`: dense p95 `1.401 ms`, FTS p95 `0.763 ms`, table `2.039 MiB`
- `N=5,000`: dense p95 `3.953 ms`, FTS p95 `1.925 ms`, table `9.945 MiB` (`pg_dump`/`pg_restore` verified)
- Controlled failures (`7/7` passed): DB unavailable detected, wrong-dim/NaN/zero embeddings rejected, fail-closed unknown provider rejected, quota exhaustion blocked, optimizer duplicate rejected + irregular prime-budget scaling verified (`N=10, 25, 50`).

### 4. Security Readiness & Railway Feasibility (`CP-15E` / `CP-15I`)
- **Railway Same-Origin (Recommended):** Free plan (`$0/mo`, `$1/mo` credit after 30-day `$5` trial) allows `1` project, up to `3` services (`2` needed: FastAPI+SPA+ONNX + PostgreSQL+pgvector), `1 vCPU`, `512 MiB` RAM/service, `0.5 GB` volume, idle sleep after 5–10 min. Verified full FastAPI+ONNX peak (`281.07 MiB`) fits cleanly within `512 MiB`.
- **Vercel Hobby (Rejected):** Explicitly prohibits commercial/SaaS use under Vercel ToS; split hosting adds unnecessary cross-origin cookie/CSRF complexity.
- **Staging Deployment Gate (`CP-15K`):** Railway CLI is not installed and no Railway MCP integration is authenticated in this session. Private staging deployment awaits owner Railway authentication and independent staging secrets (`JWT_SECRET_KEY`, `INTERNAL_INGEST_API_KEY`, `DATABASE_URL`, `SMTP_*` / staging tester allowlist).

### 5. Rollback Instructions
1. **Runtime rollback:** Switch `railway.toml` `dockerfilePath` back to root `Dockerfile`, set `EMBEDDING_BACKEND=torch`, `VECTOR_BACKEND=chroma`, `MATCHING_ALGORITHM=cp11_default`.
2. **Schema rollback:** `python -m alembic downgrade e5f6a7b8c9d0` (drops `influencer_vectors`, `ingestion_provider_quotas`, `creator_provenance_records` without touching `influencers` or dropping the shared `vector` extension).
3. **Application rollback:** Redeploy a prior verified image or SHA after checking schema compatibility. Record any Git rollback as a new revert commit on the appropriate branch.

### 6. Authorized Real Creator Pilot Plan (`CP-16` Ready)
- Target: `50` unique validated creators (`10` per niche across Tech, Fashion, Food, Education/Coding, Travel) using `app/services/ingestion_v2/` (`youtube_data_api_v3` 30-day TTL, `instagram_graph_api` OAuth consent, `first_party_creator_portal`), expanding in bounded batches toward `500` ONLY after written company admin approval of provider terms, derived-metric permissions, retention/deletion, and daily quota budgets.

## CP-15 Free-tier staging release procedure · 2026-12-06

**Current target:** The existing Supabase staging project is in Sydney (`ap-southeast-2`). Render has provisioned the Free Singapore service from the existing Blueprint at CI-tested `6e4353580f95d461c75ecc25aefc3a3f6c06aa91`. The first startup failed while loading the database CA file. Reuse the service and hold a retry until the migration, environment values, CA secret file and hosted security gates are ready. [Render service](https://dashboard.render.com/web/srv-dcaq0n2vcj2c73ari3o0)

Use Render Free for the same-origin FastAPI and SPA container, and Supabase Free PostgreSQL with `pgvector`. Singapore is listed by both providers. Render publishes 0.1 CPU, 512 MB RAM, 15-minute idle spin-down and about a minute to wake. Supabase lists a 500 MB database limit and pausing after a week of inactivity. Check the authorized company workspaces for the actual allocation, region, verification prompts, commercial eligibility, and remaining build, egress and compute allowances. [Render allocation](https://render.com/articles/from-side-project-to-production-scaling-your-first-app) · [Render Free](https://render.com/docs/free) · [Render regions](https://render.com/docs/regions) · [Supabase regions](https://supabase.com/docs/guides/platform/regions) · [Supabase pricing](https://supabase.com/pricing)

Northflank advertises an always-on Sandbox with two services, two jobs, one database and up to $20 of monthly resources. Its general compute list includes a 0.2 vCPU / 512 MB allocation, but the company workspace must confirm that allocation, region and permitted commercial use on Sandbox. Northflank requires an eligible account and a valid payment method to create resources. Railway Free remains the third choice. Its current docs specify 1 vCPU and 0.5 GB maximum per service, $1 recurring monthly usage and idle sleep. Confirm restricted outbound access for the actual account before relying on the Supabase pooler. [Northflank pricing](https://northflank.com/pricing) · [Northflank compute plans](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas) · [Northflank terms](https://northflank.com/legal/terms) · [Railway Free](https://docs.railway.com/pricing/free-plan)

1. In a dedicated synthetic-only Supabase staging project, disable the Data API, enable database TLS enforcement, and allowlist the actual Render service's outbound CIDRs and the authorized migration runner. Verify that the restrictions cover the session pooler. If the free workspace cannot enforce them, hold deployment. [Supabase Data API](https://supabase.com/docs/guides/api/securing-your-api) · [Supabase network restrictions](https://supabase.com/docs/guides/platform/network-restrictions) · [Render outbound addresses](https://render.com/docs/outbound-ip-addresses)
2. Download the project CA from Supabase. From an authorized, allowlisted runner, use the candidate image with `DATABASE_SSL_MODE=verify-full`, `DATABASE_SSL_ROOT_CERT` pointing to its CA file, `DATABASE_SEARCH_PATH=public,extensions` and an administrator-managed `MIGRATION_DATABASE_URL` supplied only to that process. Use the dashboard's IPv4 session pooler connection string (port 5432), with the `postgresql+asyncpg://` scheme and TLS configured through the application settings above. Confirm the target staging project and record `alembic current` before and after `python -m alembic upgrade head`. Compare the final revision with `python -m alembic heads`. Perform migrations before changing the deployed SHA. [Supabase verified TLS](https://supabase.com/docs/guides/platform/ssl-enforcement) · [Supabase session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits)
3. Grant the independent runtime role database connect, schema usage and only the application DML and sequence permissions needed. Check readiness and verify that the runtime role lacks DDL authority and write privileges on `alembic_version`. Store only that role's `DATABASE_URL` and the CA secret file (`supabase-ca.pem`) in Render. The Blueprint sets a two-connection pool, no overflow, one worker, and startup Alembic disabled.
4. Set the exact HTTPS origin, independent staging token and JWT key, hostname-scoped reCAPTCHA keys and HTTPS transactional-email credentials for a verified sender. Deploy using `engineering/deployment/render.yaml` from the manually promoted, CI-verified SHA. The shared HTTPS Basic staging credential uses username `staging` and a random token of at least 43 characters. Give it only to authorized testers. It gates the application and leaves account-level login, session, CSRF and rate-limit checks enabled. Public health endpoints expose only status in staging.
5. Treat the direct peer as the rate-limit IP until trusted ingress is confirmed. Validate proxy behavior with Render's actual topology and verify account authentication, reCAPTCHA, cookies, CSRF and the private-origin gate over HTTPS. Render appends forwarding information, so an arbitrary first forwarded address is unsuitable for rate limiting. Keep external LLM calls and background ingestion disabled. [Render ingress and forwarding](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain)
6. Run the same-origin flow first and time a natural wake. Exercise login, create and edit a brief, matching, shortlists, comparison, analytics, CSV and cross-account isolation. Verify persistence after restart. Grow synthetic data through 50, 100, 250 and 500 while logging memory, CPU, network latency, build and runtime allowance. Perform embedding generation outside the request path. Hold the real-creator pilot pending staging acceptance and source permissions.

### Authorized Operator Runbook for Hosted Rollout Recovery (CP-15R–CP-16)

**Current checkpoint (2026-12-07):** The Render Free service `srv-dcaq0n2vcj2c73ari3o0` already exists at `https://matchinfluence-staging.onrender.com`. The second deployment of `6e43535` failed at startup configuration validation rather than the earlier missing-CA error. The CA loading stage passed; authenticated database TLS remains unverified. Render has the exact frontend origin and allowed origin. The read-only Supabase connection reports zero public application tables and pgvector not installed. Nine required manually configured environment keys remain absent.

**Recovery candidate:** `production/cp15-recovery` at code checkpoint `7d6928e0fb89f574693544f87b20d27f651687d7`. [Recovery CI](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47692933100). Full CI and hosted acceptance are gates, not claimed successes. The previous CI-verified release remains `9752b426698c57a82b09da86d5611fd143046784`. Do not promote or deploy the recovery branch until its required CI jobs pass and the release is reviewed. Keep the sole existing service, manual deployments, and separate migration/runtime roles. ChatGPT is coordinating the cloud deployment; do not run simultaneous infrastructure mutations.

1. The eligible authorized company administrator must confirm project identity, rotate any active historically exposed credentials, and provision the approved migration runner with `MIGRATION_DATABASE_URL` plus a separate `RUNTIME_DATABASE_URL` for the runtime role. Never send secrets through chat, use them as process command-line arguments, commit them, or copy OAuth tokens. Use the approved secret manager to inject the values into the authorized runner's process environment. The migration URL must never be present in Render's runtime environment.
2. Use the official project CA, `DATABASE_SSL_MODE=verify-full`, `DATABASE_SEARCH_PATH=public,extensions`, and `DATABASE_STATEMENT_CACHE_SIZE=0`. The hosted project ref must be explicit: `kwvvccntkfwksfzekjem`. Use the dashboard-provided IPv4 session pooler on port 5432, not the transaction pooler. Disable or appropriately restrict the Data API; verify database network restrictions and actual Render egress and runner access. Do not weaken TLS, grant anonymous access, or bypass read-only MCP restrictions.
3. From the administrator-approved runner, using the reviewed and fully CI-verified recovery code and securely injected credentials, run the initializer in check-only mode with the explicit project ref before any mutation. The approved operator then runs the apply mode only after reviewing the target and authority. Keep sanitized output in the gitignored temporary directory.

   ```powershell
   # Run in an approved shell with credentials already securely injected.
   # Do not paste or print credential values.
   $env:EXPECTED_SUPABASE_PROJECT_REF = "kwvvccntkfwksfzekjem"
   $env:DATABASE_SSL_MODE = "verify-full"
   $env:DATABASE_SSL_ROOT_CERT = (Resolve-Path "tmp/supabase-ca.pem").Path
   $env:DATABASE_SEARCH_PATH = "public,extensions"
   $env:DATABASE_STATEMENT_CACHE_SIZE = "0"
   .\.venv\Scripts\python.exe engineering/deployment/init_supabase_staging.py --check-only --expected-project-ref kwvvccntkfwksfzekjem --out-json tmp/supabase_preflight.json
   ```

   The authorized operator can proceed to `--apply` only after the preflight and deployment gates pass. Verify Alembic head `f6a7b8c9d0e1`, all 18 application tables, pgvector, vector dimensions, scoped privileges and RLS, separate runtime identity, bounded pool and read-only migration metadata. Do not import legacy data.
4. On the existing Render service, retain the mounted CA at `/etc/secrets/supabase-ca.pem` and the configured frontend origin. The administrator must securely provision the remaining runtime settings: `DATABASE_URL`, independent `JWT_SECRET_KEY`, `STAGING_ACCESS_TOKEN`, `INTERNAL_INGEST_API_KEY`, `EMAIL_API_URL`, `EMAIL_API_KEY`, `SMTP_FROM_EMAIL`, `RECAPTCHA_SITE_KEY`, and `RECAPTCHA_SECRET_KEY`. Use an authorized compatible HTTPS email provider with verified sender and staging-specific reCAPTCHA. Save without deploying until preflight is complete. Keep the migration credential outside Render.
5. After all four CI jobs and security/credential gates pass, promote the reviewed code to development and release using non-force updates, then deploy the exact validated release SHA. Verify startup, health, HTTPS staging access, actual database TLS, email and CAPTCHA, then complete the 50–500 synthetic-only cloud acceptance and browser workflows. Catalogue fingerprint scans and legacy Chroma cache behavior require performance/regression verification; do not interpret local rehearsal timing as cloud timing.
6. No public launch, billing changes, real creator ingestion, or main merge without separate authorization. Report credential names and status only. Historical credential rotation and company review of public repository visibility remain outstanding.
