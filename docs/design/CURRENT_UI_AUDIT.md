# MatchInfluence V3 — Current Frontend UI/UX Audit

> **Audited Baseline:** `frontend-ui/` on `production/frontend-experience` (branched from `dda3034`)  
> **Baseline Screenshots:** `docs/evidence/frontend/baseline/current-auth-desktop.png` (1440×900), `docs/evidence/frontend/baseline/current-auth-mobile.png` (390×844)

## 1. Visual & Unslop Audit Findings

1. **Generic AI-Template Signals:**
   - Lavender/oatmeal tint bleeds across surfaces (`--color-primary: #847796`, `--color-primary-container: #e6d6fa`) with low-contrast muted lavender text and soft decorative ambient mesh blobs on the authentication split panel.
   - Repetitive card-inside-card nesting across `Creators.tsx`, `Analytics.tsx`, and `ShapeABrief.tsx`, reducing scannability for high-density creator comparisons.
   - Inline styles mixed with page-specific CSS (`Authentication.tsx`, `Analytics.tsx`, `Creators.tsx`) causing inconsistent spacing off the 4px grid.
2. **Information Hierarchy & Wasted Space:**
   - Auth left panel occupies 50% of the desktop viewport with large empty ambient space and static proof cards rather than showcasing the product's actual semantic + deterministic matching workflow.
   - `Creators.tsx` uses tall stacked cards that force excessive vertical scrolling when comparing 10–25 creators on CPE, budget fit, reach fit, and authenticity.
3. **Accessibility & Contrast Gaps:**
   - Muted lavender-on-oatmeal badges and placeholder text sit near or below WCAG AA `4.5:1` contrast.
   - Missing consistent `:focus-visible` keyboard focus rings across custom buttons, tabs, and filter pills.
   - `prefers-reduced-motion: reduce` is not enforced for slide/fade entrance animations.
4. **Missing / Incomplete Interaction States:**
   - Missing structured empty states with clear recovery actions (e.g., no campaigns yet, zero matched creators, unavailable creator pricing vs `$0`).
   - Missing inline budget-fit / reach-fit / missing-pricing badges matching the hardened `CP-04` API contract (`budget_fit`, `reach_fit`, `pricing_available`, `engagement_available`).
   - No error-retry banner pattern or optimistic loading skeletons across `MyBriefs`, `Creators`, and `Analytics`.
   - `Analytics.tsx` export buttons trigger `window.alert(...)` instead of a real client-side CSV export or disabled state.
