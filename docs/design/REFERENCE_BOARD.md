# MatchInfluence V3 — Design Reference Board (`docs/design/REFERENCE_BOARD.md`)

This board records the product and platform references studied to inform **Serene Logic: Lavender Glass** without copying any single product.

| Reference | Principle Studied | Applied in MatchInfluence |
| :--- | :--- | :--- |
| **Apple HIG — Materials & Liquid Glass (WWDC 2025 / Session 219)** | Optical depth, frosted translucent navigation layers over restrained color variation, specular inner top-edge highlights (`inset 0 1px 0`), adaptive solid content layers, reduced-transparency fallbacks, mobile bottom sheets. | Floating `GlassFloating` sidebar & topbar, `GlassElevated` auth card & command palette, `GlassSheet` desktop drawer / mobile bottom sheet, `SolidEditorial` opaque tables/charts, live `Glass` vs `Solid` toggle in Settings. |
| **Linear** | Calm keyboard-first workspace navigation, collapsible left rail, subtle active-route bar, crisp spacing rhythm. | Collapsible floating sidebar (`248px` ↔ `76px`), active lavender left pill bar, `Ctrl/Cmd+K` global shortcut. |
| **Attio** | High-density creator/contact comparison tables paired with slide-over dossier sheets. | `Creators` primary table view with Table/Grid segmented toggle and `GlassSheet` creator dossier drawer. |
| **Raycast** | Fast keyboard-driven command palette with instant filtering and arrow-key navigation. | `CommandPalette` (`Ctrl+K`) wired to real routes, visual preference toggles, and Sign Out. |
| **Stripe** | Clear distinction between estimated vs. measured data, restrained chart palettes, scannable tabular numbers. | `Analytics` Recharts scatter & CPE bar charts in `#5A4E6B` / `#847796`, explicit `Estimated pre-campaign metrics` labeling, formula-safe CSV export. |
| **Vercel** | Responsive toolbar composition, clean empty/error states, zero horizontal overflow across viewports. | `GlassToolbar` wrapping cleanly down to `320px`, Hairline empty states, retryable error banners. |


## CP-08 Optical Glass References

| Reference | Used for |
| :--- | :--- |
| https://developer.apple.com/design/human-interface-guidelines/materials | Glass belongs to the controls and navigation layer; content layer stays opaque; reduced-transparency fallback. |
| https://developer.apple.com/documentation/technologyoverviews/liquid-glass | Layered depth, specular highlights, adaptive material. |
| https://developer.apple.com/videos/play/wwdc2025/219/ | Lensing, thickness hierarchy, scroll-edge behavior. |
| https://21st.dev/ | Catalog reference only; no component installed (MCP key not configured here, no new dependencies adopted). |
| SVG `feDisplacementMap` via `backdrop-filter: url()` | Progressive Chromium-only refraction on glass surfaces; WebKit and Firefox receive blur plus saturation. |

Web output is an approximation of Apple's native rendering, not an equivalent. The research summaries were gathered through web search; the Apple pages were not read in full.
