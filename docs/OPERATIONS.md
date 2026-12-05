# MatchInfluence V3 — Operations Runbook

## Core Operational Procedures (Completed Across Phases 4, 6, 7)

- **Database Migrations:** `alembic upgrade head` (separate from local DB bootstrap).
- **Vector Reconciliation / Rebuild:** `python -m app.services.vector_sync reconcile` / `rebuild` (Phase 4).
- **Bounded Background Ingestion:** Disabled by default (`ENABLE_BACKGROUND_INGESTION=false`); runs finite batch with Postgres advisory lock and daily/monthly caps (Phase 6).
- **Health Probes:** `GET /health/live` (process liveness) and `GET /health/ready` (PostgreSQL + ChromaDB readiness) (Phase 7).
- **Backups & Rollback:** PostgreSQL scheduled snapshots + ChromaDB volume snapshot/rebuild from PostgreSQL source of truth.
