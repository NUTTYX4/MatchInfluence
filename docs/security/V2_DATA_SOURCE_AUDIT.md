# MatchInfluence V2 — Data Source Audit & Ingestion Design (`docs/V2_DATA_SOURCE_AUDIT.md`)

> **Scope:** `CP-12` audit of existing YouTube, Gemini discovery, and Apify adapters; root causes of incomplete creator data; platform TOS & compliance review; provider-neutral V2 ingestion architecture; and `50`-pilot -> `500`-creator expansion plan.  
> **Compliance Rule:** Do **not** start collection jobs in this checkpoint. Preserve the existing `221`-creator catalogue separately for controlled comparison and compliance review.

---

## 1. Proven Audit of Existing Catalogue & Adapters

### A. Current 221-Creator Catalogue Health (`docs/CP10_DATABASE_INVENTORY.md`)
| Platform | Creators | Positive Followers | Engagement Field Present | Positive Price | Missing Bio | Missing Niche Tags | Stable `platform_user_id` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Instagram (`10` Apify + `160` Apify Premium) | `170` | `109` (`64.1%`) | `170` (legacy unverified sample sizes) | `0` (`0%`) | `67` (`39.4%`) | `115` (`67.6%`) | `0` (`0%`) |
| YouTube (`51` YouTube API) | `51` | `51` (`100%`) | `51` (legacy flag; channel API lacks likes/comments) | `0` (`0%`) | `1` (`2.0%`) | `16` (`31.4%`) | `0` (`0%`) |
| **Total** | **`221`** | **`160` (`72.4%`)** | **`221`** | **`0` (`0%`)** | **`68` (`30.8%`)** | **`131` (`59.3%`)** | **`0` (`0%`)** |

### B. Code-Level Root Causes of Incomplete Data (`app/services/data_scraper/scraper.py`)
1. **YouTube Adapter (`fetch_youtube_profile`, lines 27–98):**
   - Queries only `channels?part=snippet,statistics` (`1` quota unit) and falls back to `search?type=channel` (`100` quota units) for non-`UC...` targets.
   - **Never fetches recent videos (`playlistItems` + `videos?part=snippet,statistics`)**, so `has_engagement_metrics=False`, `total_likes=0`, `total_comments=0`, `recent_posts=""`, and `niche_tags=[]`.
   - `_safe_str()` (line 22) strips all non-ASCII characters (`encode("ascii", "ignore")`), corrupting international creator names, bios, and accents (e.g., `café`, Hindi/Spanish/European bios).
2. **Instagram / Apify Adapter (`fetch_instagram_profile`, lines 101–148):**
   - Calls an external Apify actor (`APIFY_INSTAGRAM_URL`) which scrapes public Instagram web pages without first-party Meta authorization.
   - Returns `niche_tags=[]`, no `price_per_post`, no location/audience demographics, and brittle `latestPosts` fields (accounting for `61` Instagram records with `0` followers and `67` missing bios in the legacy `221` dump).
3. **Gemini Discovery / Sanitizer (`app/services/data_scraper/sanitizer.py` & `app/services/llm.py`):**
   - `sanitize_profile_data()` relies on LLM extraction for `extracted_niche_tags`; when LLM keys are disabled or fail, `niche_tags` remains empty (`131 / 221` profiles).
   - No deterministic keyword/taxonomy tagger exists as a zero-cost fallback.
4. **Pricing & Identity Gaps (`app/services/data_service.py`):**
   - Neither YouTube nor Instagram public APIs expose commercial sponsorship rates — `0 / 221` creators have pricing. Rates must come from **creator self-onboarding / verified rate cards** or authorized agency imports, never scraped guesses.
   - Legacy rows were imported before `platform_user_id` was populated (`0 / 221`), preventing rename-safe deduplication.

---

## 2. Platform Terms, Permissions & Compliance Review

| Source | Official Authorization Path | Retention, Refresh & Deletion Rules | Derived Metrics & Scraping Rules | V2 Compliance Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **YouTube Data API v3** | Official Google Cloud project + API key / OAuth for channel owners (`channels`, `playlistItems`, `videos`). | **YouTube API Services Developer Policies §III.E.4:** Stored API data must be **refreshed or deleted within 30 calendar days**. | **Prohibited by default** to create independent derived metrics (e.g., custom engagement/authenticity scores) or store > 30 days **unless** approved under Google's *Additional Policies for Derived Metrics & Data Storage* (permits up to 36 months for approved stats + mandatory prominent disclosure that derived metrics are independently calculated). | **PERMITTED WITH CONTROLS:** Implement 30-day refresh/TTL purge by default; apply for Google Additional Policies before publishing derived YouTube scores publicly. |
| **Meta Instagram Graph API / Creator Discovery API** | Official Meta App Review + `instagram_creator_marketplace_discovery` (Creator Discovery API) or authorized `business_discovery` / creator OAuth (`Instagram Login`). | Must honor Meta Platform Terms data-deletion callbacks, user revocation, and cache refresh limits. | **Meta Platform Terms strictly prohibit automated web scraping** and third-party scraping proxies. Only Business/Creator accounts are accessible via sanctioned APIs. | **AUTHORIZED API OR CREATOR OPT-IN ONLY:** Do not use Apify or third-party scrapers to circumvent Meta restrictions in production. |
| **Apify Third-Party Instagram Scraper** | Third-party actor scraping public Instagram endpoints. | Unclear provenance; breaks whenever Instagram changes anti-scraping protections. | Conflicts with Meta's anti-scraping prohibition. | **QUARANTINE / DEPRECATE FOR PRODUCTION:** Retain existing `170` legacy rows strictly in an isolated historical evaluation cohort until legal/compliance sign-off; do **not** run new Apify production collection. |
| **Creator Self-Onboarding & Agency Rate Cards (First-Party)** | Direct creator or agency submission with explicit consent & TOS acceptance. | Controlled by MatchInfluence privacy policy + user deletion requests (GDPR/CCPA). | Fully permitted; the **only** reliable, compliant source for `price_per_post`, `price_currency`, deliverables, and contact details. | **PRIMARY V2 PATH FOR RATES & OPT-IN PROFILES.** |

---

## 3. Proposed Provider-Neutral V2 Ingestion Architecture

```
[Authorized Source Adapter] -> [Schema & Unicode Validator] -> [Normalizer & Deterministic Tagger]
        -> [Stable Identity Resolver (platform + platform_user_id)] -> [Completeness & Provenance Scorer]
        -> [PostgreSQL Upsert + Freshness TTL] -> [Transactional Vector Sync / Outbox]
```

### Mandatory Pipeline Capabilities
1. **Discovery & Adapter Interface:** Abstract `CreatorSourceAdapter` with explicit `source_type` (`youtube_api_v3`, `instagram_graph_api`, `creator_opt_in`, `synthetic_eval`), `quota_cost_units`, and `compliance_tier`.
2. **Validation & Unicode-Safe Normalization:** Replace ASCII-stripping `_safe_str()` with UTF-8 NFKC normalization + control-character stripping (preserving international scripts & accents).
3. **Stable Identity & Deduplication:** Require non-null `(platform, platform_user_id)` on all new V2 records; resolve username renames cleanly without duplicating rows.
4. **Provenance & Freshness Management:** Track `source_adapter`, `source_fetched_at`, `expires_at` (`fetched_at + 30 days` default for YouTube API fields), `deletion_requested_at`, and `catalogue_cohort` (`legacy_221` vs `v2_authorized_pilot` vs `v2_production`).
5. **YouTube Engagement Upgrade (Quota-Efficient):** Fetch `channels?part=snippet,statistics,contentDetails` (`1` unit) + `playlistItems?playlistId=<uploads>&maxResults=10` (`1` unit) + `videos?part=snippet,statistics&id=<10 ids>` (`1` unit) = **`3` quota units per creator** (vs `101` units when using `search`!) to obtain real `recent_posts` titles, `engagement_sample_size`, `total_likes`, `total_comments`, and `avg_views`.
6. **Completeness Score, Job Recovery & Quota Enforcement:** Reuse the existing dedicated-connection advisory lock (`app/services/batch_ingestion.py`), billable-unit accounting (`billable_units_used`), and dead-letter retry queue; add per-batch quality gate aborting if completeness drops below `80%`.

---

## 4. Phased Catalogue Expansion Plan (Gated — Not Started)

- **Legacy Cohort Preservation:** Keep the existing `221`-creator catalogue untouched and tagged `legacy_221` for A/B benchmarking and compliance review.
- **Phase 1 — Authorized Pilot (`50` profiles, `10` per niche):**
  - Strictly YouTube Data API v3 (`channels` + `playlistItems` + `videos`, `~150` quota units total — well within YouTube's `10,000` daily free units) + creator self-onboarded / authorized Instagram Graph test profiles.
  - Validate `>= 95%` non-empty bios, `>= 90%` deterministic/curated niche tags, `100%` populated `platform_user_id`, `0` duplicates, and `100%` vector parity before expanding.
- **Phase 2 — Controlled Production Expansion (`500` validated creators — `CP-16`):**
  - `100` Technology & Gadgets
  - `100` Fashion & Lifestyle
  - `100` Food & Restaurants
  - `100` Education & Coding
  - `100` Travel & Lifestyle
  - Execute in bounded batches of `25–50` profiles with automated duplication, completeness, and quota audits after each batch. Never fabricate missing rates, location, engagement, or authenticity claims.

---

## Addendum — CP-12A Compliance Primitives Implemented

- Provider-neutral ingestion contracts and compliance enforcement are now implemented in [`app/services/ingestion_v2/`](../app/services/ingestion_v2/) and documented in [`docs/V2_DATA_PIPELINE_IMPLEMENTATION.md`](V2_DATA_PIPELINE_IMPLEMENTATION.md).
- Unauthorized scrapers (`unverified_scraper`, `instagram_scraper`, `tiktok_scraper`, `html_scraper`) are explicitly blocked with `ComplianceBlockedError`, YouTube Data API v3 records are clamped to `<= 30 days` (`DEFAULT_YOUTUBE_TTL_DAYS = 30`), Instagram Graph API requires an explicit `consent_reference`, and field-level permissions (`FieldPermissionPolicy`) govern pricing/contact/engagement storage.
- Zero live scraping or unauthorized collection was executed.
