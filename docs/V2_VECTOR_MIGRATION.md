# MatchInfluence V2 — Full `pgvector` Lifecycle & Staging Migration (`CP-14D`)

**Branch:** `production/frontend-experience`  
**Evidence:** [`docs/evidence/v2/lightweight_app_benchmark.json`](evidence/v2/lightweight_app_benchmark.json) · [`docs/evidence/v2/pgvector_prototype.json`](evidence/v2/pgvector_prototype.json)  
**Alembic Migration:** [`alembic/versions/f6a7b8c9d0e1_cp14d_cp12b_pgvector_and_pipeline.py`](../alembic/versions/f6a7b8c9d0e1_cp14d_cp12b_pgvector_and_pipeline.py)

---

## 1. Resolved External Review Gaps

1. **Reversible Alembic Migration (`f6a7b8c9d0e1`):** Creates `vector` extension (when available on PostgreSQL) and canonical `influencer_vectors` table (`influencer_id UUID PRIMARY KEY REFERENCES influencers(id) ON DELETE CASCADE`, `platform`, `embedding vector(384)`, `embedding_dim`, `model_version`, `model_revision`, `provenance`, `document_text`, `search_tsv tsvector`, platform/model/GIN indexes). `downgrade()` drops only `influencer_vectors` and **never drops the shared `vector` extension**.
2. **Zero Unconditional ChromaDB Imports:** `app/database.py` lazily imports `chromadb` only inside `get_chroma_collection()`. Verified in `Dockerfile.lightweight`: `VECTOR_BACKEND=pgvector` runs end-to-end with `chromadb` completely uninstalled.
3. **Full Lifecycle Routing:** `app/services/vector_sync.py` (`upsert_vector_to_store`, `delete_influencer_vector`, `sync_influencer_vector`, `reconcile_pending_vectors`, `rebuild_vector_index`), `app/services/matching.py`, `app/database.py` (`check_vector_health`), and `/health/ready` in `app/main.py` all route through the configured `VECTOR_BACKEND`.
4. **Dual-Query Context Scoring Parity & Validation:** `ChromaVectorRepository.query_dual` now computes exact context cosine similarity for niche candidates outside the context top-K, matching `PgVectorRepository.query_dual`. Both repositories enforce `validate_embedding()` (rejecting wrong dimensions, NaN/Inf, and zero vectors), and `PgVectorRepository` filters by `embedding_dim` and `model_version` to prevent mixed-model corruption.

---

## 2. Private Staging Copy Verification (221 Canonical Creators)

Executed against a disposable `pgvector/pgvector:0.8.1-pg16` database (preserving the live PostgreSQL database and live `chroma_data/` untouched):

| Verification Check | Result | Detail |
| --- | --- | --- |
| Canonical UUIDs imported | **221 / 221** | Zero of the 15 legacy Chroma orphan vectors imported |
| ONNX FP32 vector rebuild (`vector_sync rebuild`) | **221 / 221 synced (`0` failed)** | Completed in `7,307.39 ms` inside lightweight container |
| Orphan vectors (`LEFT JOIN influencers`) | **0** | Enforced structurally by FK `ON DELETE CASCADE` |
| Canonical Top-10 Parity vs. Legacy ChromaDB | **1.0000 (`10 / 10`)** | Exact top-10 canonical overlap |
| `pg_dump` / `pg_restore` MD5 Parity | **PASSED** | `4e8f89600eabded65428a649ec116320` matched pre/post restore |
| Alembic Downgrade & Re-Upgrade Round-Trip | **PASSED** | `f6a7b8c9d0e1 -> b6ea8ede11c7 -> f6a7b8c9d0e1` |

---

## 3. Active Store Preservation

`VECTOR_BACKEND` remains defaulted to `chroma` in `app/config.py` so the active local stack and legacy `Dockerfile` remain unchanged until owner cutover approval.
