# CP-10 historical data comparison

The authorized OneDrive project folder was accessible. The historical SQLite catalogue and JSON export were read successfully. Windows marked the HNSW binary files and the JSON export as cloud-backed at initial inspection. The HNSW files were inventoried by name and size. The historical binary index was not opened through a Chroma client because its IDs were already accounted for.

| Source | Collection | Metadata IDs | Dimension | Overlap with current PostgreSQL |
|---|---|---:|---:|---:|
| OneDrive Chroma | `influencer_embeddings` | 221 | 384 | 221 |
| Current configured Chroma | `influencer_embeddings` | 236 | 384 | 221 |
| Current configured Chroma | `influencer_profiles` | 2 | 384 | Outside the matching collection |

All historical matching IDs overlap the current matching collection. All 221 normalized platform/username pairs also overlap the canonical PostgreSQL catalogue. The historical collection has no duplicate natural-key groups and no additional creator for import. It contains 221 documents and 90 populated niche-tag entries. It has no separate price, engagement or scrape-time metadata fields. The SQLite migration groups have the same latest versions locally and historically (queue 2, metadata 6, system 10). The shared dimension is insufficient to establish the historical embedding model. The current vectors were produced with the configured all-MiniLM-L6-v2 model during the reviewed repair.

The historical `data/data.json` contains 50 creator entries and 10 campaigns and is byte-identical to the current repository fixture. Its 50 creator keys do not overlap the populated catalogue. It contains 11 Instagram and 8 YouTube entries, with 31 on unsupported platforms. The export has no stable provider IDs, scrape timestamps or pricing units. Although 46 entries contain positive numeric prices, provenance and currency could not be established. Zero records were eligible for import. No PostgreSQL dump or backup was found in the inspected original project files. Historical scripts were inventoried and left unexecuted. No historical files, data or credentials were copied into the repo.

The canonical catalogue remains 221 PostgreSQL creators with complete coverage in the current matching collection. The 15 pre-existing orphan vector IDs remain preserved. Creator ages, missing stable platform IDs, absent usable pricing and unverified location data continue to limit acceptance. [Inventory](CP10_DATABASE_INVENTORY.md)

## Gemini application migration

The application uses the explicit `LLM_PROVIDER=gemini` adapter and the configured `GEMINI_API_KEY`. Campaign analysis is separate from the discovery model setting. Matching explanations require a separate opt-in and use at most one structured request for up to five candidates. The historical scrubber now cleans text locally. Mocked adapter tests cover structured output, inferred audience, quota rejection and invalid types. [Provider verification](PROVIDER_VERIFICATION.md)
