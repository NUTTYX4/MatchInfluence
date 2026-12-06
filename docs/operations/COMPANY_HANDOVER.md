# MatchInfluence V3 — Company Handover Guide (Backend Gate Edition)

> **Status:** Updated at Backend Approval Gate (`CP-02`). Final frontend & release sections will be completed after Phase 10–13 approval.

## 1. Required Company-Managed Services & Credentials

| Service | Mandatory? | Environment Variables | Notes |
| :--- | :---: | :--- | :--- |
| Railway / Container Host | Mandatory | `PORT`, `ENVIRONMENT=production`, `FRONTEND_URL`, `ALLOWED_ORIGINS` | Minimum recommended: **2 GB RAM, 1–2 vCPU**, persistent volume mounted at `/data/chroma` |
| Managed PostgreSQL 16 | Mandatory | `DATABASE_URL`, `DATABASE_SSL_MODE=verify-full`, `DATABASE_SSL_ROOT_CERT` | Run `alembic upgrade head` separately with a migration role before deployment |
| Auth Signing Secret | Mandatory | `JWT_SECRET_KEY` (>=32 random chars) | App fails fast on startup if missing or weak in production |
| Internal Ingestion Auth | Mandatory if ingesting | `INTERNAL_INGEST_API_KEY` | Required for `POST /influencers/ingest` service calls |
| SMTP Transactional Email | Mandatory for prod auth | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS=true` | Configure SPF/DKIM/DMARC on sender domain |
| Google reCAPTCHA | Recommended in prod | `RECAPTCHA_ENABLED=true`, `RECAPTCHA_SECRET_KEY`, `RECAPTCHA_MIN_SCORE=0.5` | Server-side verified on `/auth/register` and `/auth/login` |
| Google OAuth 2.0 (OIDC) | Optional | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Callback: `https://<domain>/auth/oauth/google/callback` |
| Microsoft Entra ID (OIDC) | Optional | `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_TENANT_ID`, `MICROSOFT_ALLOWED_TENANT_IDS`, `MICROSOFT_REDIRECT_URI` | Callback: `https://<domain>/auth/oauth/microsoft/callback` |
| LLM Provider | Optional | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_NAME` | Deterministic ranking works even if LLM is disabled/unavailable |
| Background Ingestion | Disabled by default | `ENABLE_BACKGROUND_INGESTION=false`, `INGESTION_MAX_PROFILES_PER_RUN`, `INGESTION_DAILY_LIMIT`, `INGESTION_MONTHLY_LIMIT`, `GEMINI_API_KEY`, `YOUTUBE_API_KEY`, `APIFY_TOKEN` | Keep disabled until spending limits & provider policies are approved |

## 2. Measured Resource Profile & Hosting Recommendation

- **Clean Local Startup:** `2.49s` (lazy ChromaDB & lazy `all-MiniLM-L6-v2` loading).
- **API Health Latency:** `/health/live` `7ms`; `/health/ready` `796ms` (cold Chroma init).
- **Memory Budget:** ~150 MB baseline + ~500–700 MB when CPU PyTorch + `all-MiniLM-L6-v2` loads on first embedding call.
- **Recommended Initial Production Sizing (Commercial Use — Do Not Use Free Tier):**
  - **App Service (Railway):** 1 worker (`UVICORN_WORKERS=1`), **2 GB RAM, 2 vCPU**, 5–10 GB persistent volume at `/data/chroma`.
  - **PostgreSQL:** Managed PostgreSQL 16 with automated daily snapshots.

## 3. Operations & Recovery

- **Migrate:** `alembic upgrade head`
- **Vector Outbox Reconcile:** `python -m app.services.vector_sync reconcile`
- **Full Vector Rebuild from Postgres:** `python -m app.services.vector_sync rebuild`
- **Bounded Batch Refresh (when enabled):** `python scripts/run_weekly_scraper.py`
- **Mandatory Owner Action:** Rotate previously committed GitHub PAT, Google API key, and Apify token identified in `docs/PRODUCTION_AUDIT.md`.
