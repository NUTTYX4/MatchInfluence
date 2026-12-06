# MatchInfluence V2 — Matching API, Shortlists & Comparison Workflows (`CP-11D` & `CP-13B`)

**Branch:** `production/frontend-experience`  
**Browser Evidence:** [`docs/evidence/v2/browser_workflows.json`](evidence/v2/browser_workflows.json)  
**Screenshots:** [`docs/evidence/v2/screenshots/`](evidence/v2/screenshots/)

---

## 1. CP-11D — Public Matching API & Experimental Hybrid Algorithms

- **Public Schema Exposure (`app/schemas/campaign.py`, `app/main.py`, `frontend-ui/src/api/client.ts`):**
  - `MatchResultItem` now exposes `relevance_score`, `data_confidence`, `data_confidence_tier`, `data_quality_reasons`, `recommendation_evidence`, and `explanation_source`.
  - `MatchRunResponse` and `GET /campaigns/{id}/analytics` expose `ranking_algorithm_version` and real `data_coverage_summary` (High/Med/Low confidence counts, average relevance, engagement/pricing coverage).
  - Analytics CSV export includes all V2 columns with spreadsheet formula-injection protection.
  - Historical `MatchResult` rows with `NULL` V2 fields remain cleanly readable (verified by `test_cp11d_match_api_exposes_v2_fields_historical_nulls_and_mmr_diversity`).
- **Corrected Experimental Algorithms (`app/services/matching.py`):**
  - `cp11_default` remains the default; cross-encoder remains disabled by default.
  - `weighted_rrf` combines independent dense and lexical (`query_fts` on `pgvector` or independent token ranking) retrieval.
  - `weighted_rrf_mmr` performs real greedy Maximal Marginal Relevance (`lambda = 0.70`) over candidate embeddings (`repo.get_embeddings()`), verified by automated test showing MMR promotes a diverse candidate over a near-duplicate.
- **Hardened Shortlist Optimizer (`app/services/shortlist_optimizer.py`):**
  - Rejects duplicate `creator_id`s, enforces `MAX_OPTIMIZER_CREATORS = 100`, `MAX_SUBSET_SIZE = 10`, `MAX_DP_STATES = 250_000`, and `MAX_BNB_NODES = 100_000`.
  - Distinguishes `allowed_platforms` (eligibility filter) from `mandatory_platforms` (coverage guarantee).
  - Explicitly treats summed relevance as a ranking objective, not measured campaign ROI.

---

## 2. CP-13B — Persistent Shortlists, Creator Comparison & Recommendation Feedback

- **Backend Hardening (`app/routers/shortlists.py`):**
  - Atomic conflict-safe upsert (`ON CONFLICT (campaign_id, influencer_id) DO UPDATE`).
  - Explicit note clearing (`notes: null` or `""` clears persisted note via `model_fields_set`).
  - Pagination (`limit`, `offset`), per-campaign cap (`200`), CSRF protection, mutation rate limits, and strict `owner_id` isolation (`404` on cross-user access).
  - Comparison scores strictly scoped to `campaign.revision` (`score_status: "current" | "outdated" | "unavailable"` — stale scores are never silently displayed as current).
  - Budget optimizer remains disabled (`budget_optimizer_available: false`) unless at least 2 compared creators have verified, current, same-currency rate cards in `creator_provenance_records` (`has_pricing=True` alone does NOT enable optimization).
  - Feedback validates `(campaign_id, match_run_id, influencer_id)` alignment (`400` if mismatched).
- **Customer-Facing Serene Logic: Lavender Glass UI (`Creators.tsx`, `Analytics.tsx`):**
  - Replaced browser-local shortlist storage with server-persisted campaign shortlists (zero silent localStorage imports across campaigns/accounts).
  - Added campaign-specific `All Matches` / `Shortlisted` toggle, Relevance & Evidence Coverage columns, Creator Detail Drawer with persistent status/notes/clear + Relevant/Not-a-fit feedback with reason selector, responsive Side-by-Side Comparison Sheet (2–4 creators), and Analytics Data Coverage KPIs.

---

## 3. Headless Chromium 6-Viewport Verification

Executed via `node scripts/verify_v2_workflows_browser.mjs`:
- Shortlist status + note persistence across browser reload: **PASSED**
- Explicit note clearing: **PASSED**
- Recommendation feedback submission: **PASSED**
- Side-by-side comparison sheet rendering & disabled optimizer banner: **PASSED**
- Responsive horizontal overflow checks across `320×568`, `390×844`, `768×1024`, `1024×768`, `1440×900`, `1920×1080` (`/creators` & `/analytics`): **`12 / 12` PASSED (`0 px` overflow)**, **`0` console errors**, **`0` page errors**.
