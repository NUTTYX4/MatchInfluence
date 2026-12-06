# MatchInfluence V3 — Design System Specification (`DESIGN.md`)

> **Approved Direction:** **Serene Logic: Lavender Glass**  
> **Status:** `IMPLEMENTED_AND_BROWSER_VERIFIED` (`CP-07` on `production/frontend-experience`)  
> **Awaiting:** Final External Review Gate (ChatGPT) before merge to `main`.

---

## 1. Brand Identity & Preserved Oatmeal Lavender Color System

The user approved the **Editorial Ledger** layout and interaction architecture while preserving the original **MatchInfluence — Serene Logic Oatmeal Lavender** color identity. All core brand tokens live centrally in `frontend-ui/src/styles/lavender-glass.css` so future theme updates remain single-source:

| Token | Hex | Usage |
| :--- | :--- | :--- |
| `--color-primary` | `#847796` | Primary lavender accent, chart series, borders |
| `--color-primary-dim` | `#5A4E6B` | Accessible AA+ primary buttons, active nav indicators, focus rings |
| `--color-primary-container` | `#E6D6FA` | Lavender containers, avatars, active badges, Hairline fills |
| `--color-on-primary` | `#FEF7FF` | Primary button foreground |
| `--color-on-primary-container` | `#554966` | Foreground on lavender containers |
| `--color-secondary` / `--color-secondary-container` | `#675D55` / `#EEE0D5` | Oatmeal secondary accents & warm badges |
| `--color-tertiary` / `--color-tertiary-container` | `#252833` / `#E0E2F1` | Charcoal headings & cool lavender tint |
| `--color-surface` / `--color-background` | `#FAF9F5` / `#F5F4F0` | Warm ivory & oatmeal atmospheric canvas |
| `--color-surface-container-lowest` | `#FFFFFF` | Opaque editorial surfaces (tables, forms, charts) |
| `--color-on-surface` / `--color-on-surface-variant` | `#30332F` / `#5D605B` | Primary & secondary readable ink |
| Semantic Success / Warning / Error | `#15803D` (`#DCFCE7`) / `#9A600C` (`#FEF3C7`) / `#A8364B` (`#FCE8E8`) | Budget fit, warnings, validation errors |

*Note: Previous terracotta concept prototypes under `docs/design/concepts/` are retained strictly as historical exploration artifacts and are NOT used in `frontend-ui/src/`.*

---

## 2. Typography

- **Interface & Body:** `Inter` (clean SaaS legibility, system sans-serif fallback).
- **Brand Wordmark, Section Headings & Labels:** `Space Grotesk` (distinctive geometric warmth).
- **Numerical Telemetry:** `JetBrains Mono` with `font-variant-numeric: tabular-nums` for match scores, reach, budgets, and estimated CPE.

---

## 3. Lavender Glass Material Architecture

Glass belongs primarily to the **navigation and interaction layer** (floating sidebar, sticky topbar, toolbars, command palette, popovers, sheet frames). Content-heavy surfaces (creator tables, brief forms, charts, drawer body) use **`SolidEditorial`** (`#FFFFFF`) for guaranteed WCAG 2.2 AA readability.

- **Primitives (`frontend-ui/src/components/ui/GlassPrimitives.tsx`):** `GlassSubtle`, `GlassFloating`, `GlassElevated`, `GlassLavenderTint`, `SolidEditorial`, `GlassButton`, `GlassSegmentedControl`, `GlassToolbar`, `GlassPopover`, `GlassSheet`.
- **Accessibility Fallbacks:** `@supports not (backdrop-filter)` solid fallback, `prefers-reduced-transparency: reduce` + `[data-transparency="reduced"]` solid high-contrast mode, `prefers-reduced-motion: reduce` + `[data-motion="reduced"]`, and restored `:focus-visible` outlines (`2.5px solid #5A4E6B`).
- **Hairline Illustrations (`HairlineIllustration.tsx`):** Restrained isometric SVG figures in `#5A4E6B`, `#847796`, `#E6D6FA`, and `#252833` used on Authentication, Brief Builder processing, and Empty states.

---

## 4. Related Design Documentation

- Reference Board: `docs/design/REFERENCE_BOARD.md`
- Motion System: `docs/design/MOTION_SYSTEM.md`
- Component Inventory: `docs/design/COMPONENT_INVENTORY.md`
- Screen Status Matrix: `docs/FRONTEND_STATUS.md`


---

## 5. CP-08 Liquid Glass Refinement (supersedes opacity values in section 3)

- Palette unchanged. Glass fills are now translucent gradients (about 28-54% for subtle and floating layers, 58-84% for modal layers) over an oatmeal-lavender ambient field, with 165-190% backdrop saturation and a masked specular rim.
- Dense content (tables, charts, forms, drawer body, palette wells) stays near-opaque.
- A single moving spring lens marks the selection in every segmented control, the sidebar and the command palette.
- Chromium gets progressive SVG refraction on glass bars; other engines get blur plus saturation. Reduced transparency swaps all fills for solid surfaces and removes rims.
- Known limits: native Apple rendering is not reproducible in a browser; Firefox/WebKit and composited contrast were not measured; card-to-detail is a root view-transition crossfade.

## 6. CP-09 Sidebar and copy refinement

The active route uses the moving glass lens and semantic current-page state. The leading stripe was removed. The lens observes its track and selectable targets and preserves in-flight motion across layout changes. The palette, fonts, glass materials and preference fallbacks remain in use. [Before, after and motion evidence](docs/evidence/frontend/cp09-polish/)
