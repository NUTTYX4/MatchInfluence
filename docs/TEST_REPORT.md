# MatchInfluence V3 — Test Report

> **Policy:** Only executed test runs are recorded here. Unexecuted tests are never marked as passed. External-provider live smoke tests requiring unavailable company credentials are explicitly marked `BLOCKED`.

---

## Execution Log

### Run 001 — Toolkit & Audit Verification (2026-12-06)
- **Tested Revision:** `b2c605deceb86490a0eda91fc9634c3a39da0779` (+ local `.agents/skills/` and `docs/`)
- **Environment:** Windows 11, PowerShell 5.1, Git 2.55.0, Node v24.17.0, Python 3.11.9, Docker 29.9.3
- **Exact Commands:**
  1. Frontmatter validation across `.agents/skills/*/SKILL.md`
  2. Sanitization scan on `docs/TOOLCHAIN.md`
  3. Redacted secret scan across `git log --all`
- **Results:** Passed: `28` skills validated | Failed: `0` | Skipped: `0`
- **Notes:** Redacted git history scan detected historical credential patterns (recorded in `docs/PRODUCTION_AUDIT.md`, no values logged).

---

## External Provider Live Verification Matrix (Company Credentials Required)

| Integration | Local Mocked CI Status | Live Production Smoke Status | Reason |
| :--- | :---: | :---: | :--- |
| Google OIDC | Pending (`TEST-01`) | `BLOCKED` | Requires company Google OAuth client credentials |
| Microsoft Entra ID OIDC | Pending (`TEST-01`) | `BLOCKED` | Requires company Entra app registration |
| Transactional Email (SMTP) | Pending (`TEST-01`) | `BLOCKED` | Requires company SMTP & verified sender domain |
| Google reCAPTCHA | Pending (`TEST-01`) | `BLOCKED` | Requires company reCAPTCHA site/secret keys |
| LLM Provider / Gemini | Pending (`TEST-01`) | `BLOCKED` | Requires company-approved API keys & budget |
| YouTube Data API / Apify | Pending (`TEST-01`) | `BLOCKED` | Requires company-approved API keys & spending limits |
