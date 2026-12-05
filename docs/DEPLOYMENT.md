# MatchInfluence V3 — Deployment Guide

## Recommended Production Architecture (Phase 7)

- **Single Railway Application Service:** FastAPI serving both REST APIs and the compiled React SPA from one public origin (eliminates cross-origin cookie/CORS complexity).
- **Managed PostgreSQL:** Railway PostgreSQL (or company-managed Postgres with SSL).
- **Persistent Volume:** Mounted at `/data/chroma` for ChromaDB vector persistence.
- **Single Worker Initially:** Predictable memory footprint for CPU-only `all-MiniLM-L6-v2` embeddings.
- **Optional Split Architecture:** Vercel frontend + Railway backend behind same-origin API proxy (`vercel.json`).

*(Detailed Docker, Railway, Vercel, migration, and benchmark specifications will be completed in `DEP-01`.)*
