# MatchInfluence V2 — SaaS Feature Expansion Roadmap (`docs/V2_FEATURE_ROADMAP.md`)

> **Scope:** `CP-13` SaaS feature expansion prioritized by **Customer Value**, **Development Effort**, and **Infrastructure Cost**, preserving the approved **Serene Logic: Lavender Glass** design system (`DESIGN.md`) and eliminating placeholder features.

---

## 1. Prioritized Feature Matrix

| Priority | Feature | Customer Value | Dev Effort | Infra Cost | Key Dependencies |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **P0 (Wave 1)** | **Persistent Campaign Shortlists** (replaces browser `localStorage`) | **Very High** | Low (`2–3d`) | Negligible (Postgres table) | Alembic migration + `/campaigns/{id}/shortlist` API |
| **P0 (Wave 1)** | **Side-by-Side Creator Comparison** (2–4 creators in Lavender Glass sheet/table) | **Very High** | Low (`2–3d`) | Zero (client + existing match data) | Persistent shortlists; honest missing-data rendering |
| **P0 (Wave 1)** | **Recommendation Feedback Loop** (`Relevant` / `Not a fit` + reason tag) | **High** | Low (`2d`) | Negligible (Postgres table) | Feeds CP-11 labeled evaluation & future reranking |
| **P1 (Wave 2)** | **Rate-Card Management & Verified-Rate Budget Optimization** (Pareto/knapsack) | **Very High** | Medium (`4–5d`) | Negligible (CPU `< 2 ms`) | `creator_rate_cards` table + currency parity checks |
| **P1 (Wave 2)** | **Campaign Planning & Deliverable Tracking** (status workflow: `Shortlisted -> Outreach -> Contracted`) | **High** | Medium (`4d`) | Negligible (Postgres) | Persistent shortlists + rate cards |
| **P1 (Wave 2)** | **Shareable / Exportable Campaign Reports** (CSV + print-ready Lavender Glass PDF/HTML summary) | **High** | Low–Med (`3d`) | Zero (client-side print/CSV) | Existing formula-safe CSV + Analytics API |
| **P2 (Wave 3)** | **Creator Self-Onboarding Portal** (opt-in profile + verified rate card + OAuth proof) | **Very High** | High (`6–8d`) | Low (existing FastAPI + SMTP) | CP-12 compliance review + email verification |
| **P2 (Wave 3)** | **Organization Workspaces & Multi-Tenant User Isolation** (Team invites, roles: `Owner`, `Member`, `Viewer`) | **High** | High (`6–7d`) | Negligible (Postgres RLS / scoped queries) | `organizations` + `organization_members` migration |
| **P2 (Wave 3)** | **Data Administration Dashboard** (ingestion job logs, quota usage, freshness TTLs, vector parity) | **Medium–High** | Medium (`4d`) | Negligible | Admin RBAC (`role == 'admin'`) + CP-12 pipeline |

---

## 2. Detailed Feature Specifications (Zero Placeholder Rule)

### Wave 1 — Immediate SaaS Stickiness (Lowest Cost, Highest Impact)
1. **Persistent Campaign Shortlists:**
   - Replace the CP-07 browser-only `localStorage` shortlist (`Creators.tsx`) with `campaign_shortlist_items (id, campaign_id, influencer_id, owner_id, status, notes, created_at)`.
   - Enforce campaign ownership (`owner_id` / `organization_id`), unique `(campaign_id, influencer_id)`, and optimistic Lavender Glass toggle feedback.
2. **Creator Comparison View:**
   - Select 2–4 creators from Discovery or Shortlist to open a `SolidEditorial` comparison matrix framed in `GlassElevated` showing: Relevance Score, Data Confidence tier, Audience Proxy, Verified Engagement Rate (or `Unavailable`), Verified Rate Card (or `Pricing unavailable`), Estimated CPE, and Platform.
3. **Recommendation Feedback:**
   - Compact thumbs-up / dismiss-with-reason control (`Off-topic`, `Wrong platform`, `Over budget`, `Insufficient profile info`) persisted to `recommendation_feedback`. Gives the team real labeled preference data for CP-11 offline evaluation without leaking customer data to external providers.

### Wave 2 — Commercial Campaign Execution
4. **Rate-Card Management & Budget Optimization:**
   - Allow agencies to record verified creator quotes (`price_per_post`, `price_currency`, `deliverable_type`, `verified_at`, `source`: `creator_submitted` | `agency_quoted`).
   - Run deterministic Pareto/knapsack budget optimization (`scripts/benchmark_matching_v2.py::shortlist_example()`) strictly on verified same-currency rates; creators without verified rates are never priced as `$0` and appear in a separate *"Request Quote"* tray.
5. **Campaign Planning & Reports:**
   - Track shortlist item workflow states (`Shortlisted`, `Contacted`, `Negotiating`, `Confirmed`, `Declined`) with committed vs. remaining budget bars.
   - Generate clean, authorized campaign report exports (formula-safe CSV + clean `@media print` executive dossier) clearly distinguishing **Estimated Pre-Campaign Metrics** from **Measured Post-Campaign Results**.

### Wave 3 — Scale, Compliance & Governance
6. **Creator Self-Onboarding:**
   - Dedicated opt-in flow where creators authenticate/verify channel ownership, provide structured niche tags, geographic market, and verified rate cards — solving both Meta/YouTube compliance and the `0/221` pricing gap simultaneously.
7. **Organization Workspaces & Multi-Tenant Isolation:**
   - Migrate existing users seamlessly into a default 1-seat organization; scope campaigns, shortlists, agency-private rate cards, and reports by `organization_id` with role checks (`owner`, `editor`, `viewer`) and cross-tenant regression tests.
8. **Data Administration Dashboard:**
   - Restricted to `admin` users; displays `ingestion_jobs` history, YouTube/Graph API daily/monthly quota gauges, 30-day freshness/expiry counts, `vector_sync_outbox` backlog, and manual bounded-batch triggers (still requiring explicit `ENABLE_BACKGROUND_INGESTION=true`).

---

## 3. UI & Design Continuity Guardrails

- Every new screen and control MUST reuse `frontend-ui/src/styles/lavender-glass.css` tokens (`#847796`, `#5A4E6B`, `#E6D6FA`, `#EEE0D5`, `#FAF9F5`, `#252833`) and `GlassPrimitives.tsx` (`GlassFloating`, `GlassElevated`, `SolidEditorial`, `GlassSegmentedControl` moving lens, `GlassSheet`).
- Zero fake buttons, zero `alert()` dialogs, zero unbacked persistence claims, and mandatory 6-viewport (`320×568`–`1920×1080`) zero-overflow verification before shipping each wave.

---

## Addendum — CP-13A Backend Foundations Implemented

- Persistent campaign shortlists (`GET/POST/PATCH/DELETE /campaigns/{id}/shortlist`), side-by-side creator comparison (`GET /campaigns/{id}/compare`), and recommendation feedback (`POST/GET /campaigns/{id}/feedback`) are implemented in [`app/routers/shortlists.py`](../app/routers/shortlists.py) backed by PostgreSQL tables `campaign_shortlist_items` and `recommendation_feedback` (with `owner_id` isolation and future-ready nullable `organization_id`).
- Commercial budget optimization remains explicitly disabled (`budget_optimizer_available: false`) in comparison responses until at least two compared creators have verified same-currency rates.
