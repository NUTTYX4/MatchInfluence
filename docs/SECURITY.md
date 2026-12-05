# MatchInfluence V3 — Security Posture & Controls

## Immediate Mandatory Action for Repository Owner

A redacted scan of git history confirmed that real credential patterns (GitHub PAT, Google API key, Apify token) were committed in prior commits (`e293f63`, `1f6cc51`, `30fe3bd`, `e2cddf4`, `67cb78c`, `49875dc`, `8f39f5c`). **Rotate all three credentials immediately.**

## Hardening Controls (Phases 3–7)

- Fail-fast startup validation rejecting missing/placeholder `JWT_SECRET_KEY` in production.
- Strict explicit `ALLOWED_ORIGINS` CORS policy (wildcard `*.vercel.app` regex removed).
- Security headers middleware (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security` in prod, `Content-Security-Policy`).
- Resource ownership enforcement on all campaign, match, analytics, and user endpoints.
- Dedicated service/admin authentication for `/influencers/ingest`.
- Untrusted scraped content sanitized and bounded before LLM prompts or storage.
- Validated avatar uploads (strict allowlisted image MIME types & byte size limit).
