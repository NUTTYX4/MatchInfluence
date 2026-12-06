# MatchInfluence V2 — Matching Intelligence Implementation (`CP-11C`)

**Checkpoint:** `CP-11C`  
**Branch:** `production/frontend-experience`  
**Evidence:** [`docs/evidence/v2/matching.json`](evidence/v2/matching.json)  
**Benchmark Script:** [`scripts/benchmark_matching_v2.py`](../scripts/benchmark_matching_v2.py)

---

## 1. Benchmark Methodology Corrections

Following external review of the initial CP-11 research checkpoint, the benchmark methodology was rebuilt (`v2.1-cp11c`) to eliminate data leakage and test genuine ranking behavior:

1. **Separated Development vs. Unseen Held-Out Briefs:** `132` synthetic labeled profiles spanning `5` development briefs and `10` completely unseen held-out briefs (`zero` verbatim query-phrase repetition inside positive creator bios).
2. **Hard Cases Included:** Paraphrased queries, mixed-topic creators, sparse bios, cross-domain hard negatives, and `4` multilingual profiles (Kannada, Hindi, and mixed Hindi+English).
3. **Genuine Weighted RRF Implemented:** Weighted Reciprocal Rank Fusion (`w_dense / (k + r_dense) + w_lex / (k + r_lex)`) tested at `70:30`, `80:20`, and `60:40`, alongside exact `A_cp11_production`, `B_dense_qualified`, `C_dense_lexical_boost`, and `E_weighted_rrf_70_30_mmr`.

---

## 2. Empirical Results (10 Unseen Held-Out Briefs)

| Method | NDCG@10 | P@5 | P@10 | Recall@10 | Irrelevant Rate | Abstention Rate | Mean Rank Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `B_dense_qualified` | **0.594** | **0.440** | **0.230** | **0.650** | 0.455 | 0.800 | 0.428 ms |
| `C_dense_lexical_boost` | 0.589 | 0.420 | 0.220 | 0.625 | 0.483 | 0.800 | 0.456 ms |
| `A_cp11_production` (default) | 0.586 | 0.420 | 0.220 | 0.625 | 0.483 | 0.800 | 0.442 ms |
| `E_weighted_rrf_70_30_mmr` | 0.573 | 0.380 | 0.200 | 0.575 | 0.525 | 0.800 | 0.399 ms |
| `D2_weighted_rrf_80_20` | 0.557 | 0.380 | 0.200 | 0.575 | 0.525 | 0.800 | 0.398 ms |
| `D1_weighted_rrf_70_30` | 0.556 | 0.380 | 0.200 | 0.575 | 0.525 | 0.800 | 0.397 ms |
| `D3_weighted_rrf_60_40` | 0.556 | 0.380 | 0.200 | 0.575 | 0.525 | 0.800 | 0.397 ms |

*All methods achieved `100%` platform compliance and `0.353` category diversity.*

### Key Finding
On genuinely paraphrased held-out queries without verbatim query overlap, BM25/RRF (`0.556–0.557` NDCG@10) underperformed dense-qualified retrieval (`0.594`) and the existing CP-11 production algorithm (`0.586`) because lexical token overlap introduces false-positive noise when creators describe their niche with different vocabulary. Therefore:
- `MATCHING_ALGORITHM` remains defaulted to `cp11_default` in `app/config.py`.
- `dense_qualified`, `dense_lexical_boost`, `weighted_rrf`, and `weighted_rrf_mmr` are implemented behind explicit, loaded feature flags (`MATCHING_ALGORITHM`, `MATCHING_RRF_DENSE_WEIGHT`, `MATCHING_RRF_LEXICAL_WEIGHT`) for controlled offline/shadow evaluation.

---

## 3. Multilingual Probe (`all-MiniLM-L6-v2` Limitation)

- **UTF-8 Preservation Fixed:** `_safe_str()` in `app/services/data_scraper/scraper.py` now uses Unicode NFKC normalization, preserving Kannada, Hindi/Devanagari, and accented Latin scripts while stripping control characters and supplementary-plane emoji.
- **Model Limitation Proven:** On `sentence-transformers/all-MiniLM-L6-v2`, a mixed Hindi+English food profile (`ml_hi_food`) qualified (`niche_cosine=0.3408`, `context_cosine=0.4108`), whereas a pure Hindi Devanagari profile (`ml_hi_pure`) scored `niche_cosine=0.0617`, `context_cosine=0.0914` and **did not qualify**. Reliable pure non-Latin retrieval requires migrating to a multilingual embedding model in a future phase.

---

## 4. Relevance vs. Data Confidence Separation

Implemented in `app/services/scoring.py`, `app/services/matching.py`, `app/models/campaign.py`, and Alembic migration `e5f6a7b8c9d0_cp11c_cp13a_v2_foundations.py`:
- `relevance_score` is persisted and serialized independently from `data_confidence` (`0..100`), `data_confidence_tier` (`High` / `Medium` / `Low`), `data_quality_reasons`, `recommendation_evidence`, and `match_runs.ranking_algorithm_version`.
- Missing creator pricing lowers `data_confidence` with an explicit reason string and **never** penalizes topical `relevance_score`.
- All new columns are nullable, preserving every existing historical match run and result.

---

## 5. Shortlist Optimizer (`app/services/shortlist_optimizer.py`)

- Operates strictly in integer minor monetary units (`rate_minor`, `budget_minor`) to prevent floating-point drift.
- Enforces verified rates, exact currency match, expiration check, required platforms, and deliverable compatibility; excludes unpriced creators cleanly into `excluded_unpriced_ids`.
- Preserves individually dominated creators that combine into globally optimal multi-creator subsets.
- Validated against exact brute-force oracle at `N=10`: `exact_match_with_bruteforce = true` (`selected=['c2','c5','c7']`, `score=1640`, `cost=10000`).
- Scaling median runtime: `N=10 -> 0.074 ms`, `N=25 -> 0.189 ms`, `N=50 -> 0.494 ms`.
- Remains disabled in commercial comparison APIs (`budget_optimizer_available: false`) until at least two compared creators have verified same-currency rates.
