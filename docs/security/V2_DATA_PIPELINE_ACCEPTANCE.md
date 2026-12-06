# MatchInfluence V2 — Persisted Data Pipeline Acceptance (`CP-12B`)

**Branch:** `production/frontend-experience`  
**Implementation:** [`app/services/ingestion_v2/`](../app/services/ingestion_v2/)  
**Migration:** [`alembic/versions/f6a7b8c9d0e1_cp14d_cp12b_pgvector_and_pipeline.py`](../alembic/versions/f6a7b8c9d0e1_cp14d_cp12b_pgvector_and_pipeline.py)  
**Tests:** [`tests/test_v2_integration.py`](../tests/test_v2_integration.py)

---

## 1. Fail-Closed Authorized Source Registry

Replaced the legacy provider-name blocklist with an explicit allowlist (`AUTHORIZED_SOURCE_REGISTRY` in `app/services/ingestion_v2/compliance.py`):
- **Authorized Providers:** `youtube_data_api_v3` (30-day max TTL), `instagram_graph_api` (requires explicit OAuth `consent_reference`, 30-day TTL), and `first_party_creator_portal` (requires `consent_reference`, verified rate cards permitted).
- **Fail-Closed Guarantee:** Any unlisted or unknown provider (e.g., `random_unlisted_vendor_xyz`, `mystery_scraper_v9`) is rejected immediately with `ComplianceBlockedError`.
- **Field-Level Permission Ceilings:** Enforces `allow_public_profile`, `allow_engagement_metrics`, `allow_contact_info`, `allow_pricing_data`, `allow_audience_demographics`, and `allow_derivative_embeddings` against the provider's authorized ceiling.

---

## 2. Persisted Atomic Quotas, Provenance & Expiration Propagation

- **Atomic PostgreSQL Quotas (`PersistentQuotaService` -> `ingestion_provider_quotas`):** Conditional atomic `UPDATE ... WHERE used_units + :units <= daily_limit` guarantees daily budgets cannot be bypassed across process restarts or concurrent workers.
- **Idempotent Batch Imports (`PersistedIngestionPipeline.import_batch`):** Deduplicates by stable `(platform, platform_user_id)`, records persistent `IngestionJob` runs, upserts `Influencer` + `CreatorProvenanceRecord` (including `collected_at`, `expires_at`, `deletion_policy`, `data_quality_status`, all 6 permission flags, and verified rate cards), enforces retry limits on transient errors, and syncs vectors through the active `VECTOR_BACKEND` only when `allow_derivative_embeddings=True`.
- **TTL Expiration Propagation (`propagate_expired_deletions`):** Removes expired `CreatorProvenanceRecord` entries and propagates vector deletion through `delete_influencer_vector`.

---

## 3. Mocked / Synthetic Fixture Adapters & Live-Collection Gate

Implemented in `app/services/ingestion_v2/adapters.py`:
- `YouTubeDataApiV3FixtureAdapter`: normalizes official channel + recent-video fixtures (computing engagement rate strictly from observed likes + comments, clamping TTL to `<= 30 days`).
- `InstagramGraphApiFixtureAdapter`: normalizes authorized professional-account fixtures with explicit `consent_reference`.
- `FirstPartyCreatorPortalAdapter`: normalizes creator self-onboarding submissions with verified commercial rate cards.

**Live Collection Status:** `ENABLE_BACKGROUND_INGESTION` remains `false`. Zero live scraping or unauthorized collection was executed. Live collection remains gated on written company administrator approval of provider permissions and quota allowances.
