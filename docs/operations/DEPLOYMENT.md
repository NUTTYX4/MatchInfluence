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
