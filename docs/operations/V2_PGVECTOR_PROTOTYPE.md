# MatchInfluence V2 — Reversible `pgvector` Prototype (`CP-14B`)

**Checkpoint:** `CP-14B`  
**Branch:** `production/frontend-experience`  
**Evidence:** [`docs/evidence/v2/pgvector_prototype.json`](evidence/v2/pgvector_prototype.json)  
**Verification Script:** [`scripts/verify_pgvector_prototype.py`](../scripts/verify_pgvector_prototype.py)  
**Application Abstraction:** [`app/services/vector_repository.py`](../app/services/vector_repository.py)

---

## 1. Architecture & Reversibility

- `app/config.py` exposes `VECTOR_BACKEND: Literal["chroma", "pgvector"] = "chroma"`.
- `app/services/vector_repository.py` defines the `VectorRepository` protocol with two implementations:
  - `ChromaVectorRepository` (default): preserves existing ChromaDB storage, collections, and all `221` creator records untouched.
  - `PgVectorRepository` (prototype): stores `vector(384)` embeddings and PostgreSQL `tsvector` FTS columns in `influencer_vectors` with `influencer_id UUID PRIMARY KEY REFERENCES influencers(id) ON DELETE CASCADE`, making orphan vectors structurally impossible.
- `MatchingOrchestrator` routes vector retrieval through `get_vector_repository()`, keeping the backend switch cleanly reversible via configuration.

---

## 2. Isolated Docker Verification Results

Verified against a disposable `pgvector/pgvector:0.8.1-pg16` Docker container (never touching live PostgreSQL or live ChromaDB files) with `36` synthetic canonical creators across `youtube`, `instagram`, and `tiktok`:

| Check | Result | Detail |
| --- | --- | --- |
| Transactional rollback leaves zero partial writes | **PASSED** | `0` rows after rolled-back transaction |
| Creator `DELETE` cascades with zero orphan vectors | **PASSED** | `0` orphan rows in `influencer_vectors` |
| PostgreSQL `tsvector` full-text search (`query_fts`) | **PASSED** | `5` relevant YouTube hits for lexical query |
| Concurrent async queries (`8` parallel workers) | **PASSED** | `143.33 ms` total wall time, all `8/8` succeeded |
| `pg_dump` / `pg_restore` MD5 checksum parity | **PASSED** | `8b21ec6f2eb681e12af337356ab9d5f1` == `8b21ec6f2eb681e12af337356ab9d5f1` |
| Migration rollback (`DROP TABLE influencer_vectors`) | **PASSED** | All `influencers` rows preserved intact |

---

## 3. Shadow Comparison vs. ChromaDB

Across `18` dual-vector queries (`6` niches × unfiltered, `youtube`-only, `instagram+tiktok`):

- **Exact top-K order match rate:** `1.0000` (`18/18` exact order matches)
- **Mean top-K overlap:** `1.0000`
- **Max cosine distance absolute difference:** `0.000000`
- **Mean query latency:** `2.546 ms` (`pgvector` exact cosine `<=>`) vs `0.857 ms` (in-memory ephemeral ChromaDB)

---

## 4. Cutover Status

`VECTOR_BACKEND` remains defaulted to `chroma`. Live ChromaDB files and the `221` existing creator records were not modified or migrated. Cutover to `pgvector` remains gated on production PostgreSQL hosting with `pgvector` extension support and explicit owner approval.
