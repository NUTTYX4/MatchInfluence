# MatchInfluence V2 — Data Pipeline & Ingestion Interfaces (`CP-12A`)

**Checkpoint:** `CP-12A`  
**Branch:** `production/frontend-experience`  
**Package:** [`app/services/ingestion_v2/`](../app/services/ingestion_v2/)  
**Tests:** [`tests/test_v2_foundations.py`](../tests/test_v2_foundations.py)

---

## 1. Scope & Compliance Boundaries

`CP-12A` establishes provider-neutral ingestion contracts and compliance validation primitives **without** executing any live scraping, unauthorized third-party collection, or paid API provisioning.

---

## 2. Implemented Primitives

1. **Provider-Neutral Contracts (`interfaces.py`):**
   - `CreatorSourceAdapter` protocol (`provider_name`, `platform`, `fetch_batch`, `normalize`).
   - `NormalizedCreatorRecord` keyed by immutable `(platform, platform_user_id)` rather than mutable handles.
   - `ProvenanceMetadata` tracking `source_provider`, `source_type`, `collected_at`, `expires_at`, `deletion_policy`, `consent_reference`, and `FieldPermissionPolicy`.
   - `IngestionJobStatus` & `IngestionJobResult` structured run reporting.
   - Classified error hierarchy: `TransientIngestionError` (retryable), `QuotaExhaustedError`, `ComplianceBlockedError` (non-retryable), `ValidationIngestionError`.
   - `QuotaLedger` enforcing hard provider unit budgets before requests exceed daily quotas.

2. **UTF-8 NFKC Normalization & Deduplication (`normalizer.py`):**
   - `normalize_utf8_text()` applies Unicode NFKC normalization, strips control characters and supplementary-plane emoji, and preserves Kannada, Hindi/Devanagari, and accented Latin text.
   - `canonical_dedup_key(platform, platform_user_id)` + `deduplicate_records()` prevent duplicate creator inserts and retain the newest `collected_at` snapshot.

3. **Retention & Compliance Enforcement (`compliance.py`):**
   - **YouTube Data API v3 (`youtube_data_api_v3`):** Clamps `expires_at` to `<= collected_at + 30 days` (`DEFAULT_YOUTUBE_TTL_DAYS = 30`, YouTube API Services Terms §III.E.4) and sets `deletion_policy = "refresh_or_delete_within_30d"`.
   - **Instagram Graph API (`instagram_graph_api`):** Requires an explicit `consent_reference` (creator/business OAuth opt-in).
   - **Unauthorized Scrapers (`unverified_scraper`, `instagram_scraper`, `tiktok_scraper`, `html_scraper`):** Rejected immediately with `ComplianceBlockedError`.
   - **Field-Level Permissions (`FieldPermissionPolicy`):** Rejects pricing, contact info, or engagement fields unless explicitly allowed by the source agreement.
   - **Expiration Helpers:** `is_record_expired()` and `purge_expired_records()` support scheduled cache purging.

4. **Structural Validation (`validators.py`):**
   - `validate_normalized_record()` checks supported platforms, required stable IDs, non-negative follower/view counts, bounded engagement rates (`[0.0, 100.0]`), ISO 3-letter currency codes when verified pricing is present, valid TTL ordering, and full compliance validation.
