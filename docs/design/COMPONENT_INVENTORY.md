# MatchInfluence V3 — Component Inventory (`docs/design/COMPONENT_INVENTORY.md`)

All reusable primitives live in `frontend-ui/src/components/ui/` and can be reviewed in development mode at `/__showcase` (`DevShowcase.tsx`).

| Component | File | Purpose & Accessibility |
| :--- | :--- | :--- |
| `GlassSubtle` | `GlassPrimitives.tsx` | Ambient frosted container (`rgba(250,249,245,0.72)`, `blur(12px)`) for concise KPI strips and auth tiles. |
| `GlassFloating` | `GlassPrimitives.tsx` | Navigation & toolbar glass layer (`rgba(255,255,255,0.78)`, `blur(18px)`). |
| `GlassElevated` | `GlassPrimitives.tsx` | Modal & auth surface (`rgba(255,255,255,0.88)`, `blur(24px)`, lavender shadow). |
| `GlassLavenderTint` | `GlassPrimitives.tsx` | Brand-tinted highlight container (`rgba(230,214,250,0.44)`) for active brief cues & Hairline stages. |
| `SolidEditorial` | `GlassPrimitives.tsx` | Opaque `#FFFFFF` surface for tables, forms, charts, and dense reading. |
| `GlassButton` | `GlassPrimitives.tsx` | `forwardRef` button supporting `primary`, `glass`, `lavender`, `ghost`, `danger` variants, `isLoading`, and `:focus-visible`. |
| `GlassSegmentedControl` | `GlassPrimitives.tsx` | Accessible `role="group"` + `aria-pressed` spring-styled switcher (Sign In/Create Account, Table/Grid, Fluid/Reduced, Glass/Solid). |
| `GlassToolbar` | `GlassPrimitives.tsx` | Floating frosted action/filter bar wrapping cleanly from `1920px` down to `320px`. |
| `GlassPopover` | `GlassPrimitives.tsx` | Click-outside + `Escape`-dismissible glass dropdown menu (`role="dialog"`). |
| `GlassSheet` | `GlassPrimitives.tsx` | Responsive floating right drawer on desktop / rounded bottom sheet on mobile (`<768px`), with focus management & `Escape`-to-close. |
| `HairlineIllustration` | `HairlineIllustration.tsx` | Pointer/touch-reactive lavender & charcoal isometric SVG (`auth`, `brief`, `matching`, `empty`), reduced-motion aware. |
| `CommandPalette` | `CommandPalette.tsx` | Global `Ctrl/Cmd+K` keyboard dialog (`role="dialog"`, `role="listbox"`, ArrowUp/ArrowDown/Enter/Escape). |
| `Icons` | `Icons.tsx` | 18 crisp inline SVG icons (zero emoji icons in UI chrome). |


## CP-08 Changes

| Component | Change |
| :--- | :--- |
| `LiquidGlassFilters` (`LiquidGlassFilters.tsx`) | New. Hidden SVG displacement filters (`lg-refract-subtle`, `lg-refract-lens`); sets `data-refraction="supported"` on Chromium. |
| `useSpringRect` (`hooks/useSpringRect.ts`) | New. Velocity-preserving spring rectangle for moving lenses. |
| `GlassSegmentedControl` | Rewritten around one shared `.lg-optical-lens` with arrow, Home and End key support. |
| `GlassSheet` | Exit transition, cached content, focus trap, scroll lock, focus restoration, mobile grabber. |
| `GlassPopover` | Coordinated exit transition. |
| `CommandPalette` | Exit transition, moving active-item lens, opaque input and list wells over frosted frame. |
| `AppLayout` | Shared nav lens, scroll-edge topbar, expanding quick search routing to `/creators?q=` or `/briefs?q=`. |
| Glass surfaces | Translucent multi-stop fills, masked specular rim (`::after`), calibrated saturation. |
