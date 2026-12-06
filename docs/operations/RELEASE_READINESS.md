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
3. **Git rollback:** Reset `production/pre-production-testing` to prior verified SHA (e.g., `a694f7963c82c5f4749b571d49d1f225759605fa`).

### 6. Authorized Real Creator Pilot Plan (`CP-16` Ready)
- Target: `50` unique validated creators (`10` per niche across Tech, Fashion, Food, Education/Coding, Travel) using `app/services/ingestion_v2/` (`youtube_data_api_v3` 30-day TTL, `instagram_graph_api` OAuth consent, `first_party_creator_portal`), expanding in bounded batches toward `500` ONLY after written company admin approval of provider terms, derived-metric permissions, retention/deletion, and daily quota budgets.
