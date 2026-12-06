# MatchInfluence V3 — Deployment Guide

## 1. Primary Production Architecture — Railway Single-Service (`railway.toml`)

- **One Public Origin:** FastAPI serves both REST APIs and the compiled React SPA (`frontend-ui/dist`) from one origin, keeping cookies strictly first-party (`SameSite=Lax`, `Secure=true`).
- **Build:** Multi-stage `Dockerfile` (Node 22 builds `frontend-ui/dist`; Python 3.11-slim installs CPU-only PyTorch `2.6.0+cpu` and pinned `requirements.txt`, runs as non-root `uid 10001`).
- **Migrations:** Executed automatically via Railway `preDeployCommand = "python -m alembic upgrade head"` before traffic shifts.
- **Health & Readiness:** `railway.toml` probes `GET /health/ready` (verifies PostgreSQL `SELECT 1` and ChromaDB collection availability); Docker `HEALTHCHECK` probes `GET /health/live`.
- **Persistent Storage:** Mount a 5–10 GB Railway Volume at `/data/chroma` (`CHROMA_DB_PATH=/data/chroma`) owned by `uid 10001`.
- **Reverse Proxy:** Set `TRUST_ALL_PROXIES=true` behind Railway's managed edge proxy so client IP rate limiting reads the edge-supplied `X-Forwarded-For` safely.
- **Sizing (Commercial Use — No Free Tier):** 1 worker (`UVICORN_WORKERS=1`), minimum **2 GB RAM, 2 vCPU** to accommodate CPU-only `all-MiniLM-L6-v2` embeddings (~500–700 MB when loaded) plus FastAPI/ChromaDB overhead.

## 2. Optional Split Deployment — Vercel Frontend + Railway Backend

Only use split deployment if company policy requires frontend hosting on Vercel:

1. Set Vercel **Root Directory** to `frontend-ui`.
2. Copy `frontend-ui/vercel.example.json` to `frontend-ui/vercel.json` and replace `YOUR_RAILWAY_BACKEND_HOST` with your live Railway backend domain (never leave placeholder hostnames in active config).
3. **Rewrite Precedence:** API rewrites (`/auth/:path*`, `/campaigns/:path*`, `/influencers/:path*`, `/match`, `/health/:path*`) MUST appear BEFORE the SPA catch-all `/(.*) -> /index.html`.
4. **Cookies & Same-Origin Proxy:** Leave `VITE_API_URL` empty on Vercel so all browser API requests go same-origin through Vercel rewrites, preserving `SameSite=Lax`, `HttpOnly`, `Secure` cookies without cross-site cookie blocking.
5. **OAuth Callbacks:** Register `https://<vercel-public-domain>/auth/oauth/google/callback` and `https://<vercel-public-domain>/auth/oauth/microsoft/callback` in Google Cloud and Microsoft Entra ID, and set `FRONTEND_URL` and `ALLOWED_ORIGINS` to `https://<vercel-public-domain>`.

## 3. Transactional Email Evaluation (SMTP vs. HTTPS API)

- Current implementation supports strict-TLS SMTP (`ssl.create_default_context()`) with bounded retries and a persistent `email_outbox` table (`app/services/email_service.py`).
- **Operational Note:** Some cloud hosts block outbound port `25` and occasionally throttle port `587`. Use authenticated port `587` (STARTTLS) with a dedicated provider (Postmark, Resend SMTP, AWS SES, or SendGrid). If the company's hosting environment blocks outbound SMTP entirely, the isolated `send_transactional_email()` function can be swapped to an HTTPS transactional email API (e.g. Postmark/Resend REST API) with zero router changes.

## 4. Provider Spending Limits & Quotas (Background Ingestion)

- Background ingestion is **disabled by default** (`ENABLE_BACKGROUND_INGESTION=false`).
- Budget guardrails count **all provider requests and retry attempts** (`provider_requests_made`), enforced via `INGESTION_MAX_PROFILES_PER_RUN=10`, `INGESTION_DAILY_LIMIT=50`, `INGESTION_MONTHLY_LIMIT=500`, and `INGESTION_JOB_DEADLINE_SECONDS=300`.
- **YouTube Data API v3:** Default quota is 10,000 units/day (`search.list` = 100 units, `channels.list` = 1 unit). At 50 requests/day max, worst-case usage stays well under 5,100 units/day.
- **Apify Instagram Scraper:** Billed per compute unit / profile result; keep `INGESTION_DAILY_LIMIT` and Apify account-level hard monthly spending caps enabled before turning ingestion on.

---

## Alternative Cloud Hosting Evaluation: Render + Supabase vs. Railway + Supabase vs. Cloudflare Pages vs. Vercel (`2026-12-06`)

### 1. Local Full-Application Benchmark: Render Free (`0.1 CPU / 512 MB`) vs. `1.0 CPU / 512 MB` (Railway Free)

Executed via [`engineering/benchmarks/benchmark_render_cpu_v2.py`](../../engineering/benchmarks/benchmark_render_cpu_v2.py) (`docs/evidence/v2/render_cpu_benchmark.json`) on the complete lightweight FastAPI + ONNX FP32 + `pgvector` Docker container against a Supabase-style `extensions` schema (`extensions.vector`), `DATABASE_STATEMENT_CACHE_SIZE=0`, bounded pool (`DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=2`), and least-privilege DML-only runtime role:

| Metric | Render Free (`0.1 CPU / 512 MB`) | `1.0 CPU / 512 MB` (Railway Free) | Notes |
| :--- | ---: | ---: | :--- |
| Cold Startup Readiness (`/health/ready`) | **14,026.50 ms** (`14.0 s`) | **1,654.97 ms** (`1.65 s`) | `8.5x` slower at `0.1 CPU` (plus Render ~45–60s spin-up wake) |
| Cold `/match` (ONNX FP32 Load + 1st Query) | **5,491.15 ms** (`5.5 s`) | **561.21 ms** (`0.56 s`) | `9.8x` slower at `0.1 CPU` |
| Warm `/match` p95 (`N=500`) | **300.97 ms** | **54.93 ms** | `0.1 CPU` exceeds `250 ms` warm p95 target; usable for private staging |
| 4x Concurrent `/match` Total (`N=500`) | **1,614.01 ms** (`1.6 s`) | **148.54 ms** | `10.9x` slower under concurrent load |
| Container Peak Memory (`memory.peak` incl. Argon2id + page cache) | **512.00 MiB** (hit 512 MB ceiling during Argon2id + ONNX overlap; did not OOM) | **310.80 MiB** | Set `PASSWORD_HASH_MAX_CONCURRENCY=1` on `512 MB` tiers to cap Argon2id spikes |

**Honest Assessment:** Render Free (`0.1 CPU / 512 MB`) works for low-traffic private staging with `PASSWORD_HASH_MAX_CONCURRENCY=1`, **but it is ~8.5–11x slower on CPU inference than 1.0 vCPU (Railway Free)** and touches the `512 MiB` cgroup ceiling (including page cache) when Argon2id password hashing runs while ONNX FP32 is loaded. **Railway + Supabase** (`1.0 vCPU`) offers substantially better headroom and latency (`54.93 ms` p95 vs. `300.97 ms`).

### 2. Supabase Free PostgreSQL + `pgvector` Compatibility

- **Plan Limits:** `500 MB` storage, `pgvector` natively supported (installed in `extensions` schema), Singapore region (`ap-southeast-1`) available, **pauses after 7 days of inactivity** (manual restore; data retained).
- **IPv4 / IPv6 & Supavisor Pooling:** Direct connections are IPv6-only on Free; **IPv4 environments (including Render) MUST use the Supavisor Shared Pooler URL** (Session Mode `:5432` or Transaction Mode `:6543`).
- **Application Hardening Implemented:**
  - `DATABASE_SEARCH_PATH=public,extensions` passed via `asyncpg` `server_settings` so `extensions.vector` resolves cleanly.
  - `DATABASE_STATEMENT_CACHE_SIZE=0` disables `asyncpg` prepared-statement caching for Supavisor/PgBouncer compatibility.
  - `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=2`, `DB_POOL_RECYCLE_SECONDS=300` keep connection usage bounded.
  - `MIGRATION_DATABASE_URL` separates the privileged migration role from the least-privilege DML-only runtime `DATABASE_URL` role.
- **Supabase Security Checklist:** Disable unused PostgREST Data API / anonymous table exposure (or enable RLS with deny-all for `anon`/`authenticated` Supabase roles since MatchInfluence uses its own FastAPI Argon2id/JWT auth), never expose `service_role` or DB passwords to the frontend, and do NOT import the legacy `221` creators or local user credentials.

### 3. Transactional Email Compatibility on Render Free

- Render Free **blocks outbound SMTP ports 25, 465, and 587** (making Gmail SMTP unusable).
- MatchInfluence supports `EMAIL_TRANSPORT=https_api` (`app/services/email_service.py`) with `EMAIL_API_PROVIDER=auto|resend|postmark|brevo|sendgrid` (auto-detected from `EMAIL_API_URL` host) using `EMAIL_API_KEY` and verified `SMTP_FROM_EMAIL`. Email verification, password recovery, and scrubbed `EmailOutbox` tracking remain 100% intact across all four providers.

### 4. Frontend Hosting Evaluation Matrix

| Option | Cookies / CSRF / OAuth | Commercial Free Eligibility | Latency & Caching | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **A. Render Same-Origin SPA** | Native same-origin `HttpOnly` cookies, `SameSite=Lax`, CSRF, OAuth callbacks intact | Free tier intended for testing/staging (`0.1 CPU` cold wake) | Zero proxy hop; never caches private `/auth`/`/campaigns` APIs | **Recommended primary private staging** (with Supabase Singapore) |
| **B. Railway Same-Origin SPA** | Native same-origin `HttpOnly` cookies, `SameSite=Lax`, CSRF, OAuth callbacks intact | Free tier (`$1/mo` credit after `$5` trial), `1 vCPU / 512 MiB` | `12–15x` faster CPU inference than Render Free | **Strongest performance alternative** (Railway + Supabase) |
| **C. Cloudflare Pages + API Proxy** | Requires Pages Functions reverse proxy (`100k req/day`, `10 ms` CPU limit) or cross-origin `SameSite=None` cookies; cache misconfig risks leaking private APIs | Commercial allowed on Free, unlimited static bandwidth | Extra edge-to-origin hop on every API call; added deployment complexity | **Not recommended now** (no measurable benefit over same-origin SPA at staging scale) |
| **D. Vercel** | Cross-origin unless proxied | **Hobby prohibits commercial/SaaS use** (`$20/seat/mo` Pro required) | — | **Rejected for Hobby** |

### 5. Portable Deployment Configuration

- **Render:** [`engineering/deployment/render.yaml`](../../engineering/deployment/render.yaml) (reuses `engineering/deployment/Dockerfile.lightweight`, Singapore region, `production/pre-production-testing`, all secrets `sync: false`).
- **Railway:** [`railway.toml`](../../railway.toml) preserved untouched (reuses `engineering/deployment/Dockerfile.lightweight`).
