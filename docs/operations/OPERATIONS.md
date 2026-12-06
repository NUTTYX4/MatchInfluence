# MatchInfluence V3 — Operations Runbook

## Core Operational Procedures

- **Database Migrations:** `python -m alembic upgrade head` (configured as `preDeployCommand` in `railway.toml`).
- **Expired Session & Token Cleanup (Scheduled Daily):**
  ```bash
  python -c "import asyncio; from app.database import AsyncSessionLocal; from app.core.security import cleanup_expired_auth_records; asyncio.run((lambda: (async_fn := __import__('types'))))"
  ```
  Recommended scheduled cron invocation:
  ```bash
  python -c "import asyncio; from app.database import AsyncSessionLocal; from app.core.security import cleanup_expired_auth_records; async def _r(): async with AsyncSessionLocal() as db: print(await cleanup_expired_auth_records(db)); asyncio.run(_r())"
  ```
- **Recoverable Email Outbox Retry:**
  ```bash
  python -c "import asyncio; from app.database import AsyncSessionLocal; from app.services.email_service import retry_failed_emails; async def _r(): async with AsyncSessionLocal() as db: print(await retry_failed_emails(db)); asyncio.run(_r())"
  ```
- **Vector Reconciliation / Rebuild:** `python -m app.services.vector_sync reconcile` / `rebuild`
- **Bounded Background Ingestion:** Disabled by default (`ENABLE_BACKGROUND_INGESTION=false`); runs finite batch with dedicated-connection PostgreSQL advisory lock, deadline, and billable unit caps (`python scripts/run_weekly_scraper.py`).
- **Health Probes:** `GET /health/live` (process liveness) and `GET /health/ready` (PostgreSQL + ChromaDB readiness).
- **PostgreSQL Backup & Restore (Verified in CI):**
  - Backup: `pg_dump "$DATABASE_URL_SYNC" > backup.sql`
  - Restore: `psql "$TARGET_DATABASE_URL_SYNC" < backup.sql`
  - Vector recovery after restore: `python -m app.services.vector_sync rebuild`
