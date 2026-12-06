# MatchInfluence V2 — SaaS Intelligence Architecture (`docs/V2_ARCHITECTURE.md`)

> **Status:** Research & Architecture Proposal (`CP-11`–`CP-17` Roadmap)  
> **Branch:** `production/frontend-experience`  
> **Accepted Functional Baseline:** `9276b96563e345b2c9f8cb5ac087baf88896af1e` (CP-10) + `ed3c025` (CP-11B)  
> **Scope Note:** This document separates **proven current-state facts** from **proposed V2 architectural upgrades**. No irreversible migration, live scraping, paid service provisioning, or public deployment is performed in this checkpoint.

---

## 1. Proven Current-State Architecture (Baseline `ed3c025`)

- **Backend Runtime:** FastAPI + Python 3.11 + Async SQLAlchemy + Alembic (`d4e5f6a7b8c9`), serving the compiled React 19 + Vite **Serene Logic: Lavender Glass** SPA same-origin (`STATIC_DIST_DIR`).
- **Authentication & Isolation:** Argon2id password hashing, HTTP-only rotating session cookies with absolute family expiry (`family_expires_at`) and idle timeout, CSRF double-submit protection, Google & Microsoft Entra ID OIDC, Google reCAPTCHA v3, and `owner_id` scoping on campaigns, match runs, and analytics.
- **Data & Vector Stores:** PostgreSQL 16 (source of truth: `221` creators — `170` Instagram, `51` YouTube; `0` positive prices; `68` missing bios; `131` missing niche tags; `0` populated `platform_user_id`s) paired with embedded `ChromaDB` (`PersistentClient`, `all-MiniLM-L6-v2` 384-dim CPU embeddings) synchronized via `vector_sync_outbox`.
- **Matching Pipeline (CP-11A/B):** Dual-query MiniLM embedding (`niche` + `niche + audience`) -> ChromaDB `fetch_k = max(num_results * 4, 64)` -> PostgreSQL hydration -> `profile_relevance()` topical/semantic qualification -> `0.10` niche-cosine banding + `45/30/15/10` composite scoring -> deterministic or optional Gemini explanations -> atomic `MatchRun` + `MatchResult` persistence.
- **Known Architectural Constraints (Proven):**
  1. Embedded PyTorch + `sentence-transformers` + `ChromaDB` peaks at **`512–609 MiB` RSS** on CPU (`docs/evidence/v2/matching.json`), exceeding Railway Free plan's **`512 MiB` (`0.5 GB`)** per-service memory ceiling.
  2. Two separate stateful stores (PostgreSQL + ChromaDB volume) complicate atomic transactional updates, backup consistency, and single-service deployment (`15` legacy orphan Chroma IDs existed in CP-10A).
  3. `app/services/data_scraper/scraper.py` tightly couples ingestion to YouTube channel-level stats (no likes/comments) and Apify Instagram scraping (compliance risk under Meta Platform Terms).

---

## 2. Proposed V2 Target Architecture (`CP-11`–`CP-17`)

```mermaid
flowchart TB
    subgraph Client["Frontend SPA (Serene Logic: Lavender Glass)"]
        UI["Brief Builder · Discovery · Shortlists · Reports · Admin"]
    end

    subgraph API["FastAPI Same-Origin API (Auth, CSRF, RBAC, Org Isolation)"]
        BriefSvc["Brief & Planning Service"]
        MatchV2["Matching Intelligence V2\n(Hybrid FTS + Dense -> RRF -> Qualification -> Confidence + MMR)"]
        ShortlistSvc["Shortlist, Rate Card & Feedback Service"]
        IngestOrch["Provider-Neutral Ingestion Pipeline\n(Discover -> Validate -> Normalize -> Dedup -> Provenance)"]
    end

    subgraph Inference["CPU Inference Layer"]
        Embed["MiniLM-L6-v2\n(ONNX INT8 Evaluated in CP-14)"]
        Rerank["Optional Cross-Encoder\n(Gated by Memory Budget)"]
    end

    subgraph Data["Unified Data Plane (Evaluated in CP-14)"]
        PG["PostgreSQL 16\n(Relational + tsvector FTS + Candidate pgvector HNSW/Exact)"]
        ChromaLegacy["ChromaDB (Retained Until CP-14 Gate Passes)"]
    end

    UI -->|Same-Origin Cookies + CSRF| API
    MatchV2 --> Embed
    MatchV2 -.->|Optional Top-K| Rerank
    MatchV2 --> PG
    MatchV2 -.-> ChromaLegacy
    IngestOrch --> PG
    ShortlistSvc --> PG
```

### Key Architectural Shifts (Proposed)

1. **Matching Intelligence V2 (`CP-11`):**
   - Replace dense-only candidate retrieval with **Hybrid Retrieval** (PostgreSQL `tsvector`/`ts_rank_cd` or BM25 lexical + dense cosine) fused via **Reciprocal Rank Fusion (RRF)**, followed by **explicit Relevance Qualification** (rejecting insufficient-evidence profiles), **Relevance vs. Data Confidence separation**, **MMR diversity** (`lambda = 0.80`), and **verified-rate Pareto shortlist optimization**.
   - Return fewer recommendations (including `0`) when catalogue evidence is insufficient rather than padding low-relevance filler.
2. **Provider-Neutral Data Intelligence (`CP-12`):**
   - Decouple ingestion behind a `CreatorSourceAdapter` protocol (`YouTubeAuthorizedAdapter`, `InstagramGraphAuthorizedAdapter`, `CreatorSelfOnboardAdapter`, `VerifiedRateCardAdapter`).
   - Retire unauthorized third-party scraping (`Apify`) for production collection; enforce per-field provenance, 30-day freshness/deletion policies (YouTube TOS III.E.4), stable `platform_user_id` deduplication, and data completeness scoring (`0–100%`).
   - Preserve the existing `221`-creator catalogue in a tagged/isolated partition (`catalogue_cohort = 'legacy_221'`) for controlled before/after benchmarking and compliance review.
3. **SaaS Multi-Tenant & Workflow Layer (`CP-13`):**
   - Introduce `Organization` and `OrganizationMember` tables (default personal workspace per user for zero-downtime migration), `CampaignShortlistItem`, `CreatorRateCard`, `RecommendationFeedback`, and `CampaignReportSnapshot` while preserving strict tenant isolation (`organization_id` + `owner_id`).
4. **Unified PostgreSQL + `pgvector` Evaluation (`CP-14`):**
   - Benchmark-proven (`docs/evidence/v2/pgvector.json`): exact search in PostgreSQL 16 + `pgvector 0.8.1` runs in **`0.199 ms` p95 at 500 rows** and **`1.352 ms` p95 at 5,000 rows** with `100%` recall and single-file `pg_dump`/`pg_restore` transactional consistency.
   - Keep `ChromaDB` intact until `pgvector` + ONNX INT8 CPU inference pass all CP-14 parity, backup/restore, and memory gates.
5. **Same-Origin Private Staging (`CP-15`):**
   - Serve the compiled React SPA directly from FastAPI on an authorized company cloud plan (preserving `SameSite=Lax` first-party cookies and avoiding cross-site cookie friction and Vercel Hobby commercial TOS violations).

---

## 3. Security, Privacy & Compliance Boundaries

- **Preserved Production Blockers (`docs/SECURITY.md`):** Historical credential rotation, owner sign-off on the 4 no-upstream-fix `chromadb==1.5.9` advisories (eliminated automatically if `pgvector` replaces `ChromaDB` in CP-14), queued email recovery token scrubbing, provider-boundary quota caps, and trusted proxy configuration remain mandatory before public launch.
- **Unpaid Inference Policy:** Never transmit confidential customer briefs, proprietary rate cards, or PII to unpaid/unapproved LLM endpoints; use deterministic templates or company-authorized paid/enterprise inference only.
- **Platform TOS Enforcement:** No automated scraping to circumvent platform authentication or rate limits; derived metrics based on YouTube API data require explicit labeling and Google Additional Policies approval for retention beyond 30 days.

---

## Addendum — V2 Foundations Implemented (`CP-11C`, `CP-12A`, `CP-13A`, `CP-14A/B`)

- **Schema (`e5f6a7b8c9d0_cp11c_cp13a_v2_foundations.py`):** Added nullable `match_runs.ranking_algorithm_version`, `match_results.{relevance_score, data_confidence, data_confidence_tier, data_quality_reasons, recommendation_evidence}`, and additive tables `campaign_shortlist_items` + `recommendation_feedback` (with `owner_id` and nullable `organization_id`).
- **Feature Flags (`app/config.py`):** `VECTOR_BACKEND` (`chroma` default | `pgvector`) and `MATCHING_ALGORITHM` (`cp11_default` default | `dense_qualified` | `dense_lexical_boost` | `weighted_rrf` | `weighted_rrf_mmr`).
- **Inference Direction Corrected by CP-14A Benchmark:** **ONNX Runtime FP32** (`251.24 MiB` container peak, `1.000000` cosine parity) replaces naive dynamic INT8 (`0.9687` Pearson `r`, failed `>= 0.98` gate) as the verified target inference runtime.
- **Existing State Preserved:** `221` creator records, ChromaDB storage, Gemini integration, Lavender Liquid Glass UI, and authentication safeguards remain intact.
