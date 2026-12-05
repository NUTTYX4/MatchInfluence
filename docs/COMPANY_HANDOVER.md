# MatchInfluence V3 — Company Handover Guide

> **Status:** Draft initialized during Phase 2 Audit. Will be completed with exact measured resource benchmarks, final environment variable matrix, OAuth callback URLs, and smoke-test checklists by Phase 9 / Phase 12.

## Required Company-Managed Services & Credentials

1. Hosting workspace (Railway recommended) + custom domain & TLS
2. Managed PostgreSQL instance + backup policy
3. Persistent volume for ChromaDB (`/data/chroma`)
4. Google OAuth 2.0 application (Client ID, Client Secret, authorized redirect URI)
5. Microsoft Entra ID application (Client ID, Client Secret, Tenant ID / authority, authorized redirect URI)
6. Google reCAPTCHA v2/v3 keys
7. Transactional email SMTP provider + verified sender domain (SPF/DKIM/DMARC)
8. Approved LLM provider API key + spending limits
9. Optional background ingestion credentials & approved budgets (Gemini, YouTube Data API v3, Apify)
