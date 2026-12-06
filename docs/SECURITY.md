# MatchInfluence V3 — Security Posture, Dependency Audit & Production Backlog

## 1. Dependency Vulnerability Remediation (`CP-05` Part A — `pip-audit`)

### Resolved Vulnerabilities (All Fixable Advisories Eliminated)
| Package | Previous Version | Updated Version | Advisories Resolved | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `PyJWT[crypto]` | `2.10.1` | `2.15.1` | **17** (100% resolved) | Eliminated all JWT verification/parsing CVEs |
| `starlette` / `fastapi` | `0.46.2` / `0.115.12` | `1.10.0` / `0.165.2` | **7** (100% resolved) | Eliminated multipart/range/middleware CVEs |
| `python-dotenv` | `1.1.0` | `1.2.4` | **1** (100% resolved) | Fixed `PYSEC-2026-2270` (`CVE-2026-28684`) |
| `pytest` (CI/dev) | `8.3.5` | `9.2.0` (`pytest-asyncio==1.5.0`) | **1** (100% resolved) | Fixed `PYSEC-2026-1845` (`CVE-2025-71176`) |
| `sentence-transformers` | `4.1.0` | `6.3.0` | **1** (100% resolved) | Fixed ML dependency advisory in `CP-06` |
| `transformers` | `4.57.6` | `5.26.0` | **6** (100% resolved) | Fixed all 6 HuggingFace Transformers advisories in `CP-06` |
| `react-router` / `react-router-dom` | `7.18.2` | Resolved via `npm audit fix` | **2** (100% resolved) | `npm audit --omit=dev` reports **0 vulnerabilities** |

### Explicitly Documented No-Upstream-Fix Advisories (CI Strict Gate Exceptions)
CI no longer suppresses `pip-audit` with `|| true`. Only the 4 advisories below — which have **no upstream fixed version (`fix=[]`)** as of `2026-12-06` in `chromadb==1.5.9` — are explicitly waived via `--ignore-vuln`:

| Advisory ID | Package | Upstream Fix | Applicability & Risk Assessment | Mitigation | Owner Approval & Review Date |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `PYSEC-2026-311` (`CVE-2026-45829`) | `chromadb==1.5.9` | None (`[]`) | Targets ChromaDB client/server HTTP API exposure | MatchInfluence uses embedded local `PersistentClient` only (no Chroma HTTP server exposed); PostgreSQL is source of truth with rebuildable vectors | Owner review required before public launch; **Re-audit by `2027-01-05`** |
| `PYSEC-2026-3813` (`CVE-2026-45830`) | `chromadb==1.5.9` | None (`[]`) | Same embedded-vs-server boundary | Same; container runs non-root (`uid 10001`) with isolated `/data/chroma` volume | **Re-audit by `2027-01-05`** |
| `PYSEC-2026-3814` (`CVE-2026-45833`) | `chromadb==1.5.9` | None (`[]`) | Same embedded-vs-server boundary | Same; no untrusted Chroma query expressions exposed directly | **Re-audit by `2027-01-05`** |
| `PYSEC-2026-3815` (`CVE-2026-45831`) | `chromadb==1.5.9` | None (`[]`) | Same embedded-vs-server boundary | Same; evaluate migrating to `pgvector` if ChromaDB fixes stall past review date | **Re-audit by `2027-01-05`** |

---

## 2. Explicit Production Security Backlog (Pre-Public-Launch Blockers)

The following items MUST be completed before public production deployment (`NO-GO` for public launch until resolved):

1. **Historical Secret Rotation (Owner Action):** Pre-`b2c605d` git commits exposed a GitHub PAT, Google API key, and Apify token (`docs/PRODUCTION_AUDIT.md`). Rotate all three credentials immediately.
2. **Queued Email Recovery Token Protection & Expiry:** `email_outbox.body_text` is scrubbed immediately upon successful delivery; for failed/pending rows, add an automated purge of `body_text` once the underlying token TTL (`15m` reset / `24h` verify) expires, or encrypt at rest before production launch.
3. **Provider-Boundary API Quota Enforcement:** Current batch ingestion enforces per-run/daily/monthly caps and counts `billable_units_used`; additionally configure hard spending caps directly in Google Cloud (YouTube/Gemini), Apify, and the LLM provider billing consoles before enabling `ENABLE_BACKGROUND_INGESTION=true`.
4. **Live External-Provider Verification:** Execute live staging smoke tests for Google OIDC, Microsoft Entra ID OIDC, Google reCAPTCHA v3, SMTP / HTTPS transactional email, LLM, and scrapers once company credentials are provisioned.
5. **Trusted Production Proxy Configuration:** Verify exact Railway edge proxy headers and set `TRUST_ALL_PROXIES=true` (or exact proxy CIDR in `TRUSTED_PROXY_IPS`) only behind the managed TLS edge proxy.

## CP-09C transactional email update

The registration and password recovery wrappers keep new tokenized message bodies in memory. The immediate delivery path retains bounded retries. After failure, the normal resend or recovery route issues a fresh token. The outbox retry worker scrubs expired legacy authentication bodies before attempting retry. Automatic maintenance of historical rows has not been scheduled. Complete legacy cleanup verification and actual provider delivery before public release.
