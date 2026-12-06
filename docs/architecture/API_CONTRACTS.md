# MatchInfluence V3 — API Contracts

> This document tracks typed request/response contracts across all backend endpoints. Updated alongside Phase 3–7 implementation.

## Endpoint Inventory (Baseline → Hardened)

| Endpoint | Auth Requirement | Status |
| :--- | :--- | :--- |
| `GET /health/live`, `GET /health/ready` | Public | Planned (`DEP-01`) |
| `POST /auth/register`, `/login`, `/refresh`, `/logout`, `/verify-email`, `/resend-verification`, `/forgot-password`, `/reset-password` | Public / Session | Hardening (`AUTH-01`, `AUTH-02`) |
| `GET /auth/me`, `PUT /auth/me` | Authenticated User | Hardening (`AUTH-02`, `AUTH-05`) |
| `GET /auth/oauth/google/start`, `/callback` | Public OIDC | Implementing (`AUTH-03`) |
| `GET /auth/oauth/microsoft/start`, `/callback` | Public OIDC | Implementing (`AUTH-04`) |
| `POST /campaigns`, `GET /campaigns`, `POST /campaigns/analyze`, `POST /campaigns/generate` | Authenticated User (owner-scoped) | Hardening (`AUTH-05`, `AI-03`) |
| `POST /match`, `GET /campaigns/{campaign_id}/analytics` | Authenticated User (owner-scoped) | Hardening (`AI-01`, `AI-02`) |
| `GET /influencers` | Authenticated User (paginated) | Hardening (`AUTH-05`) |
| `POST /influencers/ingest` | Admin / Internal Service Token | Hardening (`AUTH-05`) |
