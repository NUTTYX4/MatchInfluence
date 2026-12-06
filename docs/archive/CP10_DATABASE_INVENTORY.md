# CP-10A populated database inventory

PostgreSQL was inspected in a read-only transaction using effective local configuration. Chroma metadata was inspected using SQLite read-only mode. PostgreSQL was at Alembic revision `b2c3d4e5f6a7`. The running app reported both stores ready.

| Platform | Creators | Positive follower count | Engagement field available | Positive price | Missing biography | Missing niche tags | Last scrape UTC |
|---|---:|---:|---:|---:|---:|---:|---|
| Instagram | 170 | 109 | 170 | 0 | 67 | 115 | 2026-08-12 17:30 |
| YouTube | 51 | 51 | 51 | 0 | 1 | 16 | 2026-08-12 17:27 |
| **Total** | **221** | **160** | **221** | **0** | **68** | **131** | |

All 221 records have a stored profile URL and lack a platform user ID. There were no duplicate normalized platform/username groups and no duplicate populated platform ID groups. The latter count cannot establish stable identities because those IDs are absent. The engagement column counts field availability and does not validate measurement quality. Sources are 51 YouTube API, 10 Apify, and 160 Apify Premium. There are 288 existing niche tags, including technology and professional development. Campaign suitability still needs review.

## Matching blocker

The configured Chroma collection has 15 metadata IDs and a 384-dimensional schema. Zero IDs match one of the 221 creator UUIDs. All 15 vector IDs are unmatched and 221 PostgreSQL creators lack a corresponding Chroma ID. The vector outbox is empty. The matcher hydrates Chroma results by PostgreSQL UUID and skips orphan IDs, so a healthy readiness response gives no assurance of creator matching. Matching with the current index cannot produce a real creator result.

Before altering the live index, take a recoverable local PostgreSQL backup and a consistent copy of the configured Chroma directory with the writer stopped. Build and verify vectors from existing PostgreSQL rows in a local staging collection using the configured local embedding model. Check coverage against all 221 UUIDs and review sample results before promoting. Prefer additive upserts into the existing store once validated. Quarantine the old index and remove orphan IDs only after explicit approval. The current rebuild CLI deletes stale IDs before regenerating, so it was skipped. The reconcile CLI also cannot discover this gap from an empty outbox.

No positive creator prices were found. Historical currency cannot be inferred from the source or reporting symbol. Leave unknown prices unavailable for budget fit and CPE. Campaign currency should be stored explicitly for new records and legacy values should stay unknown unless independently documented.

[Sanitized inventory](evidence/cp10-local-acceptance/inventory.json)

## CP-10 follow-up · 2026-12-06

## Verified additive repair

After owner approval, created a private PostgreSQL custom-format backup and verified its restore catalogue. Stopped the loopback backend for a consistent Chroma copy, verified file hashes and SQLite integrity, and added 221 vectors built with cached all-MiniLM-L6-v2. All 15 old IDs remain and all 221 PostgreSQL IDs now have matching vectors. The live backend was restarted. PostgreSQL rows were preserved. No provider calls or ingestion jobs were involved. A read-only 25-neighbor query for each of the five topics returned 25 PostgreSQL candidates per topic. These candidate probes bypass campaign ranking, persistence and the frontend. [Repair evidence](evidence/cp10-local-acceptance/vector-repair.json) · [Topic probes](evidence/cp10-local-acceptance/vector-probes.json)

## CP-10 local application checkpoint

Revision `c3d4e5f6a7b8` upgraded the current populated database after an isolated downgrade/re-upgrade and verification of the existing private backups. All 221 creator UUIDs and 221-vector ID coverage were preserved. The historical comparison found no additional verified creator records. The 15 unmatched Chroma vectors remain preserved. Creator prices and historical price currency remain unknown. [Historical recovery](CP10_HISTORICAL_DATA_RECOVERY.md)
