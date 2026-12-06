# MatchInfluence V2 — Infrastructure, Free-Tier & Staging Feasibility (`docs/V2_FREE_TIER_FEASIBILITY.md`)

> **Scope:** `CP-14` Infrastructure Optimization (`PostgreSQL + ChromaDB` vs `PostgreSQL + pgvector`, CPU inference & quantized ONNX memory analysis) and `CP-15` Staging Preparation (Railway & Vercel official plan restrictions, same-origin private staging checklist).  
> **Non-Destructive Rule:** Keep the existing `PostgreSQL + ChromaDB` architecture running until `pgvector` and ONNX pass CP-14 evaluation gates. Do **not** deploy or enable billing in this checkpoint.

---

## 1. Proven Infrastructure Benchmark: `PostgreSQL + pgvector` vs `ChromaDB`

Measured locally in `docs/evidence/v2/pgvector.json` (isolated Docker container `pgvector/pgvector` PostgreSQL 16.12 + `pgvector 0.8.1`, capped at `1 vCPU`, `512 MiB` RAM) and `docs/evidence/v2/matching.json` (ChromaDB `EphemeralClient` & NumPy exact cosine on 384-dim float32 vectors):

| Metric | 500 Vectors (`pgvector` Exact) | 500 Vectors (`pgvector` HNSW) | 500 Vectors (`ChromaDB` HNSW) | 5,000 Vectors (`pgvector` Exact) | 5,000 Vectors (`pgvector` HNSW) | 5,000 Vectors (`ChromaDB` HNSW) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Query p95 Latency** | **`0.199 ms`** | `0.340 ms` | `0.522 ms` | **`1.352 ms`** | `1.016 ms` | `0.790 ms` |
| **Recall@10** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | `0.697` (`ef_search=80`) | `0.717` |
| **Storage Size** | `1.06 MiB` table | `+0.98 MiB` index | `0.73 MiB` raw | `8.16 MiB` table | `+9.77 MiB` index | `7.32 MiB` raw |
| **Build / Import Time** | `335.55 ms` COPY | `183.80 ms` HNSW | `41.42 ms` | `3,755.43 ms` COPY | `1,679.11 ms` HNSW | `431.32 ms` |
| **Container Memory** | `70.26 MiB` (idle `60.52 MiB`) | `70.26 MiB` | In-app Python RSS | `142.0 MiB` | `142.0 MiB` | In-app Python RSS |
| **Backup / Restore** | **Verified:** `pg_dump` -> `pg_restore` restored all 5,000 vectors + HNSW index with MD5 match | Same | Separate volume stop/copy required | **Verified** | **Verified** | Separate volume stop/copy required |

### Key `CP-14` Conclusions (Proven)
1. **At `500–5,000` creators, `pgvector` Exact Search (`<=>` sequential scan, zero HNSW index!) is the clear winner:** `0.199 ms` p95 at 500 rows and `1.352 ms` p95 at 5,000 rows with **`100%` Recall@10**, zero HNSW memory overhead (`~10 MiB` saved), and atomic transactional consistency with PostgreSQL relational tables + `tsvector` full-text search.
2. **Eliminates ChromaDB operational & security debt:** Replacing ChromaDB with `pgvector` removes `vector_sync_outbox` drift, eliminates orphan vector IDs (the CP-10A root bug), simplifies backups to a single `pg_dump`, and **eliminates all 4 no-upstream-fix `chromadb==1.5.9` `pip-audit` advisories** (`PYSEC-2026-311`, `3813`, `3814`, `3815`).
3. **Migration Risk Mitigation:** Keep ChromaDB active until a reversible Alembic migration adds `influencers.embedding vector(384)`, dual-read parity tests pass `100%`, and rollback is verified.

---

## 2. CPU Inference Memory Analysis & Railway Free-Tier Bottleneck

- **Proven Current Memory Footprint:**
  - `all-MiniLM-L6-v2` (PyTorch CPU) + `ChromaDB`: **`512.1 MiB` peak RSS** (`docs/TEST_REPORT.md` Run 009).
  - `all-MiniLM-L6-v2` + Cross-Encoder (PyTorch CPU): **`609.40 MiB` peak RSS** (`docs/evidence/v2/matching.json`).
  - PostgreSQL + `pgvector` (5,000 rows): **`70–142 MiB` RAM** (separate service).
- **Critical Finding:** **The current PyTorch + `sentence-transformers` backend WILL OOM-crash on Railway's Free plan (`0.5 GB` / `512 MiB` hard per-service RAM limit)** once FastAPI + Uvicorn + PyTorch + MiniLM are loaded in the same container!
- **Proposed `CP-14` Memory Reduction Path (To Benchmark Before Migration):**
  - Replace runtime `torch` + `sentence-transformers` with **`onnxruntime` (CPU) + `tokenizers` + quantized INT8 `all-MiniLM-L6-v2` ONNX** (expected runtime RSS `~140–220 MiB`, Docker image size reduction from `~1.8 GB` to `< 450 MB`, cold start `< 1.5 s`).
  - Keep `CrossEncoder` disabled on `<= 512 MiB` tiers; enable only on `>= 1 GB` tiers (`Hobby` / `Pro`).
  - *Status:* Quantized ONNX inference is **proposed for CP-14 benchmarking** (not yet benchmarked locally because `onnxruntime` is not installed in `.venv`).

---

## 3. Official Cloud Plan Restrictions & Discrepancy Audit (`CP-15`)

### A. Railway Plans (Verified December 2026)
- **Documentation Discrepancy Confirmed:** Railway's December 4 announcement and current pricing page specify **$5/month in recurring Free credits** (no credit card required), whereas an older Railway docs snapshot still lists **$1/month**. Treat **$5/month** as current pricing, while monitoring actual billing dashboard limits on the company account.
- **Railway Free Plan Hard Limits:**
  - `1` project, up to `3` services (e.g., `FastAPI + SPA` + `PostgreSQL pgvector`).
  - **Per-service compute ceiling:** **`1 vCPU` and `0.5 GB` (`500 MB`) RAM**; `1` volume up to `0.5 GB`.
  - **Idle sleeping:** Services sleep after `5–10 minutes` of inactivity (cold start on next request).
  - **Verdict for MatchInfluence:** **Not viable with current PyTorch (`512–609 MiB` RSS)**; viable for low-traffic private staging **only** after CP-14 ONNX INT8 reduces app RSS safely below `~300 MiB` (leaving headroom for Uvicorn + request buffers).
- **Railway Hobby (`$5/mo`, includes `$5` usage credit) & Pro (`$20/mo`, includes `$20` usage credit):**
  - Removes the `0.5 GB` RAM cap (up to `48 GB` on Hobby) and disables forced idle sleeping. For a company SaaS staging/production environment, **Railway Hobby/Pro on a company-owned account** is the recommended minimum tier (`~$10–$20/mo` for 1 GB app + 512 MB Postgres).

### B. Vercel Plans (Verified December 2026)
- **Vercel Hobby (`$0/mo`):** **Strictly prohibited for commercial, startup, agency, or SaaS use** under Vercel's Terms of Service. **Do NOT deploy MatchInfluence (a commercial company SaaS) on Vercel Hobby.**
- **Vercel Pro (`$20/mo` per seat, includes `$20` usage credit):** Permitted for commercial SaaS, includes spend caps and free viewer seats — **however, splitting the SPA onto Vercel introduces cross-origin cookie (`SameSite=None`) complexity** for MatchInfluence's hardened HTTP-only auth cookies.
- **Recommended Staging & Production Architecture:** **Same-origin deployment** (FastAPI serving compiled `frontend-ui/dist` behind Railway HTTPS) avoids Vercel Pro seat costs (`$20/mo` saved) and preserves strict first-party `SameSite=Lax` cookie + CSRF security.

---

## 4. Private Staging Readiness Checklist (`CP-15` — Pre-Deployment Gate)

1. **Company-Owned Accounts Only:** Provision under company Railway/Google/Microsoft/SMTP accounts (never personal hobby accounts).
2. **Resolve Outstanding Security Blockers (`docs/SECURITY.md`):**
   - Rotate all historical credentials; generate fresh `JWT_SECRET_KEY` and `INTERNAL_INGEST_API_KEY`.
   - Obtain owner sign-off on the 4 `chromadb` advisories (or complete CP-14 `pgvector` migration to remove `chromadb`).
   - Configure `TRUSTED_PROXY_IPS` / `TRUST_ALL_PROXIES` accurately for Railway's edge proxy.
   - Configure verified company transactional email sender (SMTP TLS or HTTPS API) and scrub recovery tokens on send.
3. **Access Control & Compliance:**
   - Gate staging behind private allowlist / company accounts; keep `ENABLE_BACKGROUND_INGESTION=false`.
   - Verify live Google OIDC, Microsoft Entra ID OIDC, reCAPTCHA v3, and transactional email with company staging credentials.
   - Use mocked or company-authorized paid inference — **never** send confidential customer briefs to unpaid inference tiers.

---

## Addendum — CP-14A Linux Docker ONNX & CP-14B `pgvector` Prototype Results

> Full benchmark reports in [`docs/V2_ONNX_BENCHMARK.md`](V2_ONNX_BENCHMARK.md) and [`docs/V2_PGVECTOR_PROTOTYPE.md`](V2_PGVECTOR_PROTOTYPE.md).

- **CP-14A (Isolated Linux Docker, `--cpus=1 --memory=512m`, pinned `all-MiniLM-L6-v2` revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`):**
  - **PyTorch FP32 (`matchinfluence:cp11-local`):** `2,393.90 MiB` image, `7,180.29 ms` cold start, `97.02 ms` warm p50, **`478.45 MiB`** full container peak memory (`FAIL > 300 MiB`).
  - **ONNX Runtime FP32 (RECOMMENDED):** `165.06 ms` cold start (`43.5x` faster), `4.95 ms` warm p50 (`19.6x` faster), **`251.24 MiB`** full container peak memory (**`PASS <= 300 MiB`**), **`1.000000`** pairwise cosine correlation and **`1.0000`** top-10 neighbor overlap (**`PASS >= 0.98` gate**).
  - **ONNX Runtime INT8 (dynamic `QuantType.QInt8` — REJECTED):** `503.93 MiB` image, `147.18 MiB` container peak memory, but pairwise cosine Pearson `r = 0.968677` and top-10 overlap `0.8500` (**`FAIL < 0.98` quality gate**). Previous estimates assuming INT8 would pass quality gates are superseded by this measured result.
- **CP-14B (Isolated `pgvector/pgvector:0.8.1-pg16` Prototype via `PgVectorRepository`):**
  - Passed transactional rollback, `ON DELETE CASCADE` zero-orphan check, PostgreSQL `tsvector` FTS, `8x` concurrent queries (`143.33 ms`), `pg_dump`/`pg_restore` MD5 parity, and clean rollback.
  - Shadow parity vs. ChromaDB across `18` queries: `1.0000` exact top-K order match, `0.000000` max cosine distance delta. `VECTOR_BACKEND` remains `chroma` by default.
