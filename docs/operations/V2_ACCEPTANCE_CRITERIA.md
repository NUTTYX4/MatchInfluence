# MatchInfluence V2 — Measurable Acceptance Criteria (`docs/V2_ACCEPTANCE_CRITERIA.md`)

> **Purpose:** Objective, testable exit gates for each phase of the MatchInfluence V2 SaaS Intelligence Upgrade (`CP-11`–`CP-17`). No phase may be marked `VERIFIED` without executed evidence meeting every criterion below.

---

## CP-11 — Matching Intelligence V2 Exit Criteria

| Criterion | Metric / Gate | Target Threshold |
| :--- | :--- | :--- |
| Held-out retrieval quality | `NDCG@10` on held-out labeled briefs (`>= 10` unseen briefs across 5 niches) | `>= 0.80` (strictly exceeding CP-11 proxy `0.792`) |
| Top-5 precision | `Precision@5` on held-out briefs (when `>= 5` relevant exist in catalogue) | `>= 0.70` |
| Irrelevant suppression | Irrelevant results per 10 returned (hard negatives + off-topic) | `<= 1.0` average (`<= 10%`), `0` empty-bio/insufficient-evidence profiles |
| Abstention behavior | Briefs with `< k` qualified creators | Returns only qualified rows (down to `0`) with explicit explanation |
| Platform compliance | Required platform enforcement (`YouTube` / `Instagram`) | `100%` (zero violations) |
| Relevance vs. Confidence | API & UI separation | Distinct `relevance_score` (`0–100`) and `data_confidence` (`High`/`Medium`/`Low`) |
| Metric correctness | Engagement, reach, pricing, CPE | `cpe = None` & `budget_fit = None` when rate/currency missing; views never used as engagements |
| Latency | End-to-end `/match` p95 (excluding optional LLM explanation) | `<= 250 ms` warm on CPU |

---

## CP-12 — Data Intelligence V2 Exit Criteria

| Criterion | Target Threshold |
| :--- | :--- |
| Compliance sign-off | Written owner approval for YouTube Data API v3 (30-day refresh/TTL or Google Additional Policies) and Instagram authorized path; zero unauthorized third-party scraping in production |
| Legacy preservation | Existing `221` profiles preserved intact under `catalogue_cohort = 'legacy_221'` |
| Stable identity | `100%` of new V2 profiles have non-null `(platform, platform_user_id)` and `0` duplicates |
| Data completeness (50-profile pilot) | `>= 95%` non-empty UTF-8 bios, `>= 90%` niche tags, `>= 85%` YouTube profiles with real recent-video engagement (`sample_size >= 5`), `0` fabricated prices or locations |
| Freshness & recovery | Automated `expires_at` tracking, dedicated advisory lock, billable-unit budget caps, and verified job retry tests |

---

## CP-13 — SaaS Feature Expansion Exit Criteria

| Criterion | Target Threshold |
| :--- | :--- |
| Persistent shortlists & feedback | Server-persisted in PostgreSQL with full `owner_id` / `organization_id` isolation and cross-user `403/404` regression tests |
| Creator comparison & budget optimizer | Side-by-side comparison of 2–4 creators; Pareto/knapsack optimizer excludes unknown-rate creators and matches exact reference tests |
| Reports & zero placeholders | Authorized CSV export (formula-safe) + print-ready report; `0` `alert()` calls, `0` fake buttons |
| Design & responsiveness | Preserves Serene Logic: Lavender Glass (`DESIGN.md`); `0` horizontal overflow across `320×568`, `390×844`, `768×1024`, `1024×768`, `1440×900`, `1920×1080`; `oxlint` 0 warnings/errors |

---

## CP-14 — Infrastructure Optimization Exit Criteria

| Criterion | Target Threshold |
| :--- | :--- |
| `pgvector` exact search parity | `100%` top-10 recall match against NumPy exact cosine at `500` and `5,000` vectors; p95 `<= 5 ms` |
| Backup & restoration | `pg_dump --format=custom` -> `pg_restore` verified with `100%` row count and vector MD5 match |
| Lightweight CPU inference (ONNX INT8) | Cosine similarity correlation `>= 0.98` vs PyTorch FP32 `all-MiniLM-L6-v2`; app peak RSS `<= 300 MiB` (safe headroom under 512 MiB ceiling); cold start `<= 3.0 s` |
| Security & dependency audit | Strict `pip-audit` passes with **`0` unwaived findings** (and `0` total if `chromadb` is removed) |
| Non-destructive rollback | Alembic downgrade/upgrade verified on isolated PostgreSQL before touching any staging DB |

---

## CP-15 — Staging Preparation Exit Criteria

| Criterion | Target Threshold |
| :--- | :--- |
| Plan compliance | Company-authorized Railway plan (Hobby/Pro recommended, or Free only if CP-14 RSS `<= 300 MiB`); zero commercial use of Vercel Hobby |
| Same-origin auth | Compiled SPA served from FastAPI with `SameSite=Lax`, `HttpOnly`, `Secure` cookies and CSRF protection verified |
| Security blockers closed | Historical credentials rotated, `TRUSTED_PROXY_IPS` set, live OAuth (Google + Entra ID), reCAPTCHA v3, and verified transactional email tested end-to-end |
| Privacy | Zero confidential customer data sent to unpaid inference services |

---

## CP-16 & CP-17 — Controlled Expansion (`500` Creators) & Final Real-World Acceptance

| Criterion | Target Threshold |
| :--- | :--- |
| Validated catalogue (`CP-16`) | `500` unique authorized creators (`100` each across Tech/Gadgets, Fashion/Lifestyle, Food/Restaurants, Education/Coding, Travel/Lifestyle), `0` duplicates, batch quality audits recorded |
| Final 5-domain evaluation (`CP-17`) | New unseen campaign briefs across all 5 niches show measurable `P@5`, `P@10`, `NDCG@10`, and irrelevant-rate improvement vs. CP-10/CP-11 baseline |
| Full customer journey | Saved brief creation -> editing -> rematching -> shortlisting -> comparison -> analytics -> CSV/report export -> user/org isolation -> accessibility (`WCAG 2.2 AA`, reduced motion & transparency) verified in real browser + green Linux CI & production Docker smoke |

---

## Addendum — V2 Foundations Verification Status (`CP-11C`, `CP-12A`, `CP-13A`, `CP-14A/B`)

- **CP-11C:** Corrected held-out benchmark (`10` unseen paraphrased briefs, `132` profiles) executed (`docs/evidence/v2/matching.json`); relevance vs. data confidence separation, UTF-8 preservation, and exact shortlist optimizer implemented and tested. Note: on strictly non-overlapping paraphrased briefs, `B_dense_qualified` achieved `0.594` NDCG@10 (previous `0.792` reflected verbatim-overlap leakage in the initial 5-brief prototype).
- **CP-12A:** Provider-neutral ingestion interfaces, UTF-8 NFKC normalizer, stable identity deduplication, YouTube 30-day TTL compliance, and quota ledger implemented and unit-tested (`app/services/ingestion_v2/`). Live ingestion remains disabled pending provider approval.
- **CP-13A:** Persistent campaign shortlists, creator comparison (with `budget_optimizer_available: false` when verified rates are absent), and recommendation feedback API implemented and verified with cross-user `404` isolation tests (`app/routers/shortlists.py`).
- **CP-14A/B:** Linux Docker ONNX benchmark verified ONNX FP32 (`251.24 MiB` <= `300 MiB`, `1.000000` parity) and rejected naive dynamic INT8 (`0.9687` < `0.98`). Isolated `pgvector` prototype passed all transactional, cascade, FTS, backup/restore, rollback, and `100%` Chroma shadow-parity checks.
