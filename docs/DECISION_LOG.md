# MatchInfluence V3 — Architecture & Engineering Decision Log

| ID | Date | Decision | Rationale | Status |
| :--- | :--- | :--- | :--- | :--- |
| `DEC-001` | 2026-12-06 | Base `production/backend-hardening` on `main` (`b2c605d`), not `origin/backend/ready` | `origin/backend/ready` is 20 commits behind `main`; its 2 unique commits (`e2cddf4`, `67cb78c`) are superseded by `main` | Accepted |
| `DEC-002` | 2026-12-06 | Install shared skills at `.agents/skills/` and keep machine-specific `SKILLS_INVENTORY.md` gitignored | Ensures reproducibility across Codex and Antigravity while keeping committed docs free of local paths | Accepted |
| `DEC-003` | 2026-12-06 | Preserve PostgreSQL + SQLAlchemy + Alembic + ChromaDB + FastAPI + React/Vite core architecture | Avoids unnecessary rewrite or microservices; adds minimal recoverable Postgres-to-Chroma outbox instead of introducing Redis/Celery | Accepted |
| `DEC-004` | 2026-12-06 | Use Argon2id for new password hashes with transparent bcrypt legacy verification & rehash | Meets modern OWASP password storage guidance while maintaining zero-downtime compatibility for existing bcrypt accounts | Accepted |
| `DEC-005` | 2026-12-06 | Use configurable token TTLs: Access `15m`, Refresh `7d` (Remember-Me `30d`), Recovery `15m`, Verification `24h` | Minimizes blast radius of stolen access tokens while supporting seamless refresh rotation and session-family revocation | Accepted |

## CP-11 matching and metric checkpoint

CP-11 applies a bounded topical retrieval and evidence qualifier before ranking with existing business signal weights. The [benchmark](CP11_MATCHING_EVALUATION.md) documents catalogue coverage and weaknesses.

| `DEC-006` | 2026-12-06 | Evaluate `PostgreSQL + pgvector` exact search (`<=>`) and quantized ONNX INT8 MiniLM before migrating off `ChromaDB` + PyTorch | Local Docker benchmark shows `0.199–1.352 ms` p95 with `100%` recall at 500–5,000 rows, single-dump consistency, and removal of 4 unfixed `chromadb` CVEs; PyTorch peak RSS (`512–609 MiB`) exceeds Railway Free `512 MiB` cap | Proposed |
| `DEC-007` | 2026-12-06 | Prohibit Vercel Hobby commercial deployment and Apify production Instagram scraping; target same-origin company-authorized Railway staging + YouTube Data API v3 / Creator Opt-In / Meta Graph API | Aligns with Vercel Hobby non-commercial TOS, Meta anti-scraping Platform Terms, YouTube §III.E.4 30-day refresh/derived-metrics rules, and same-origin `SameSite=Lax` cookie security | Proposed |

## DEC-V2-01 — Keep `cp11_default` as Default Matching Algorithm (`CP-11C`, 2026-12-06)
- **Decision:** Keep `MATCHING_ALGORITHM=cp11_default` as default while exposing `dense_qualified`, `dense_lexical_boost`, `weighted_rrf`, and `weighted_rrf_mmr` via loaded config flags.
- **Rationale:** On `10` genuinely paraphrased held-out briefs (`zero` verbatim overlap), weighted RRF (`0.556–0.557` NDCG@10) underperformed `B_dense_qualified` (`0.594`) and `A_cp11_production` (`0.586`).

## DEC-V2-02 — Recommend ONNX Runtime FP32 Over Naive Dynamic INT8 (`CP-14A`, 2026-12-06)
- **Decision:** Select **ONNX Runtime FP32** as the verified lightweight inference candidate and reject naive dynamic INT8 quantization (`quantize_dynamic`).
- **Rationale:** ONNX FP32 already achieves `251.24 MiB` full container peak memory (`<= 300 MiB` target), `43.5x` faster cold start, and `1.000000` exact cosine/top-10 parity, whereas naive dynamic INT8 degraded pairwise Pearson `r` to `0.9687` (failing the `>= 0.98` gate).

## DEC-V2-03 — Keep `VECTOR_BACKEND=chroma` Default Pending Hosting Cutover (`CP-14B`, 2026-12-06)
- **Decision:** Maintain `VECTOR_BACKEND=chroma` as default while keeping `PgVectorRepository` verified and ready behind config.
- **Rationale:** Preserves existing `221` creators and live ChromaDB storage untouched until production PostgreSQL hosting with `pgvector` is provisioned and approved.

## DEC-V2-04 — Fail-Closed Authorized Source Registry & Strict Verified Rate-Card Gate (`CP-12B` / `CP-13B`, 2026-12-06)
- **Decision:** Replaced provider-name blocklists with explicit `AUTHORIZED_SOURCE_REGISTRY` allowlist and gated commercial budget optimization on verified, current, same-currency `CreatorProvenanceRecord` rate cards rather than legacy `has_pricing`.
- **Rationale:** Prevents unapproved data sources from slipping through by name omission and prevents unverified/stale legacy pricing flags from unlocking automated budget optimization.

## DEC-V2-05 — Same-origin private staging on a verified free workspace · 2026-12-06

Use the checksum-verified FP32 image on Render Free and the IPv4 Supabase session pooler in the same region when authorized. Both providers publish Singapore. Keep verified TLS, database allowlisting, the disabled Data API, app-layer staging access and independent privileged migrations. Northflank requires a verified payment method and confirmation of Sandbox allocation and eligibility. Railway Free is the fallback. Keep the 350 MiB cgroup gate and collect live wake and usage data before evaluating split hosting. [Release procedure](operations/RELEASE_READINESS.md)

## DEC-V2-06 — Reuse the existing Sydney staging project · 2026-12-06

Keep Supabase in Sydney and plan Render Free in Singapore for the initial staging candidate. Measure end-to-end network latency after the private instance and verified pooler are up before deciding whether to request a regional migration. The dedicated database and privileged migration path stay gated on credentials and network restrictions.

## DEC-V2-07 — Defer Missing CA Startup Error to Validation & Retain `cp11_default` Staging Default (`CP-15R` / `CP-15X`, 2026-12-06)

- **Decision:** Keep fail-closed TLS (`SSLContext(PROTOCOL_TLS_CLIENT)` with `CERT_REQUIRED` and zero CAs loaded) when `DATABASE_SSL_ROOT_CERT` is absent during module import so startup runs `Settings.validate_production_startup()` and reports all missing staging variables coherently rather than crashing with `FileNotFoundError` at import time (`dep-dcaq0nqvcj2c73ari7gg`).
- **Decision (`CP-15X`):** Retain `MATCHING_ALGORITHM=cp11_default` as staging default while shipping `adaptive_qualified` (`+0.028` held-out NDCG@10 on `matching_cp15x.json`) and `fts_dense_rrf` behind config flags pending live synthetic and authorized pilot verification.
