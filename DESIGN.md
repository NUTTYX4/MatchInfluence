# MatchInfluence V3 — Frontend Visual Design Specification (`DESIGN.md`)

> **Status:** `AWAITING_USER_DIRECTION_APPROVAL` (CP-06 Design Direction Approval Gate — Editorial Ledger Refined)  
> **Branch:** `production/frontend-experience` (synced with verified `production/backend-hardening` @ `9740420`)  
> **Note:** Existing `frontend-ui/src/` remains untouched until the user approves the refined Editorial Ledger direction. All demonstration figures in the prototypes are explicitly labeled **Synthetic demonstration data**.

---

## 1. Design Principles (Hallmark + Unslop + Astryx + Hairline + Vercel Guidelines)

- **Zero AI Slop:** No purple-to-blue gradients, no colored glows, no decorative emoji icons, no uppercase tracked eyebrow labels, no card-inside-card nesting, no unverified accuracy claims.
- **Token-First Architecture (Astryx-Aligned):** Every color, surface, border, typography scale, spacing step (4px grid), and radius lives in `:root` CSS custom properties. Component primitives (Button, Input, Table, Card, Badge, Dialog, FilterBar, EmptyState, ErrorRetryBanner) share consistent sizing, focus rings (`:focus-visible`), and ARIA semantics without adding unnecessary runtime libraries.
- **Restrained Hairline Motion:** Single-stroke isometric SVG figures appear only in high-signal moments (Sign-in, Brief analysis, Empty workspace state) and honor `prefers-reduced-motion: reduce`.
- **Honest Data Representation:** Missing creator pricing renders explicitly as `—` / `Pricing unavailable` (never `$0.00`), and missing YouTube engagement renders explicitly as `Engagement unavailable` (never `0%`).

---

## 2. Three Distinct Visual Directions

### Direction 1: **Editorial Ledger** *(Recommended — Refined in CP-06)*
- **Initial Concept:** `docs/design/concepts/concept-1-editorial-ledger.html` (mobile overflow fixed & verified across `320–1440px`)
- **Refined Interactive Prototype (8 Views + States):** `docs/design/concepts/editorial-ledger-refined.html`
- **Refined Evidence Screenshots (15 PNGs):** `docs/evidence/frontend/refined-editorial/` covering Discovery Table, Discovery Grid, Creator Detail Slide-over Drawer, Brief Builder, Campaign History, Analytics (scatter + bar), Settings & Profile, Authentication, Loading/Empty/Error states, and 390px mobile layouts.
- **Responsive Verification:** Automated headless Chrome CDP checks passed **45 / 45** viewport assertions (`320, 390, 768, 1024, 1440px`) with `0` horizontal overflow (`scrollWidth <= innerWidth`), plus interactive verification of mobile drawer navigation, platform filtering, and Table/Grid switching.
- **Customer-Facing Copy:** Plain language throughout — removed internal engineering jargon (`384-D`, `45/30/15/10` weights) from primary UI surfaces while preserving transparent match-factor explanations in the Creator Detail Drawer.
- **Palette:** Warm stone paper `#F8F7F4` canvas, `#FFFFFF` primary sheet, `#F1EFEA` muted inset, deep charcoal `#181816` ink, `#575652` secondary ink, single terracotta-vermilion accent `#B84A27` (4.6:1+ contrast with white), forest `#1F6B48` within-budget, crimson `#A62C3B` over-budget.
- **Typography:** `Newsreader` (editorial serif display, 500) + `Plus Jakarta Sans` (UI/body, 400/500) + `JetBrains Mono` (tabular scores, CPE, budgets).
- **Layout & Navigation:** Quiet `224px` left rail collapsing cleanly on mobile; `1120px` capped main canvas; high-density scannable creator dossier table (replaces repetitive tall cards) paired with side-by-side brief extraction confirmation.
- **Data Visualization:** Precision horizontal CPE efficiency bars with explicit unpriced rows + clean scatter mapping.
- **Hairline Figure:** Isometric signal prism tilting subtly toward pointer movement.
- **Why Recommended:** Differentiates MatchInfluence immediately from generic dark or blue-gradient SaaS templates; editorial paper-and-ink hierarchy matches how marketing agencies and brand partnerships teams actually review creator dossiers, rate cards, and campaign briefs for hours without eye fatigue.

### Direction 2: **Graphite Instrument**
- **Prototype:** `docs/design/concepts/concept-2-graphite-instrument.html`
- **Screenshots:** `docs/evidence/frontend/concepts/concept-2-{workspace-desktop,workspace-mobile,auth-desktop}.png`
- **Palette:** Deep graphite `#0E1013` canvas, `#15181D` surface, `#1C2027` raised row, alabaster `#F3F4F6` primary text & CTA, calibrated amber-gold `#E09F3E` signal, emerald `#34D399` budget fit.
- **Typography:** `IBM Plex Sans` (400/500) + `IBM Plex Mono` (all telemetry & score bars).
- **Layout & Navigation:** Compact `204px` dark rail + split workbench (left: live campaign constraints & weights; right: calibrated creator matrix with inline score gauges).
- **Data Visualization:** Inline horizontal score gauges + tabular monospace telemetry.
- **Hairline Figure:** Isometric vector-lattice grid.
- **Best Fit If:** The company wants a technical, dark-mode-first quantitative workbench feel aimed at performance analysts.

### Direction 3: **Nordic Studio**
- **Prototype:** `docs/design/concepts/concept-3-nordic-studio.html`
- **Screenshots:** `docs/evidence/frontend/concepts/concept-3-{workspace-desktop,workspace-mobile,auth-desktop}.png`
- **Palette:** Cool birch-white `#F5F7F9` canvas, `#FFFFFF` modules, `#EBF0F5` recessed controls, slate ink `#14212E`, cobalt-ink `#1D4ED8` accent (6.5:1 contrast), sage `#15803D` semantic fit.
- **Typography:** `DM Sans` (400/500) + `JetBrains Mono` (scores & budgets).
- **Layout & Navigation:** Full-width `56px` top navigation bar (no left sidebar) + asymmetric 12-column split (sticky brief summary left, 2-column visual creator portfolio grid right).
- **Data Visualization:** Clean score pills and 3-column metric strips per creator card.
- **Hairline Figure:** Isometric stacked brief-cards riffle.
- **Best Fit If:** The company prefers a bright, airy top-nav workspace with card-based visual scanning over a dense dossier table.

---

## 3. Component & Dependency Strategy (Astryx + 21st.dev)

- **No unnecessary runtime bloat:** Implement the approved direction using pure CSS tokens + clean React 19 TypeScript primitives (borrowing Astryx's consistent prop conventions: `isDisabled`, `isLoading`, explicit `label`, accessible keyboard focus, and standardized empty/error/loading states) rather than pulling in heavy CSS-in-JS or unvetted third-party UI kits.
- **21st.dev Patterns:** If specialized interactive primitives (e.g., accessible combobox/command palette or date-range filter) are needed after direction approval, inspect individual component source/MIT license/a11y before adapting into the approved token system.
