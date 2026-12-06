# MatchInfluence V3 — Motion System (`docs/design/MOTION_SYSTEM.md`)

Implemented in `frontend-ui/src/styles/lavender-glass.css` and `frontend-ui/src/utils/preferences.ts`.

## Timing & Easing Tokens

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--ease-spring` | `cubic-bezier(0.22, 1, 0.36, 1)` | Sidebar collapse, `GlassSheet` entrance, `GlassPopover` pop-in, segmented control feedback, Hairline pointer parallax |
| `--ease-snappy` | `cubic-bezier(0.2, 0.8, 0.2, 1)` | Button hover/active background and border transitions |
| `--dur-button` | `150ms` | Button press (`scale(0.98)`), chip toggles, table row hover |
| `--dur-control` | `230ms` | Segmented controls, popovers, route enter (`lg-route-enter`), sidebar width transition |
| `--dur-sheet` | `320ms` | Desktop slide-over drawer (`lgSheetSlideIn`) and mobile bottom sheet (`lgSheetSlideUp`) |
| `--dur-shared` | `360ms` | Coordinated panel transitions |

## Guardrails

- Only GPU-composited properties (`transform`, `opacity`) are animated for entrances and interactions.
- Zero continuous dashboard movement (spinners and skeletons run only during active network loading).
- Full support for both OS `prefers-reduced-motion: reduce` and the in-app **Settings → Visual & Motion Preferences → Reduced** toggle (`document.documentElement.dataset.motion = "reduced"`).


## CP-08 Additions

- **Shared spring lens (`frontend-ui/src/hooks/useSpringRect.ts`):** one `requestAnimationFrame` damped spring (stiffness 360, damping 30) animates a single lens element's x, y, width and height toward the active item. Velocity is preserved when the target changes mid-flight, so rapid clicks and reversals do not restart the motion. A `ResizeObserver` and window resize snap the lens to the new layout. Reduced motion (OS or in-app) snaps instantly. Used by `GlassSegmentedControl` (Sign In/Create Account, Table/Grid, platform, motion, transparency), sidebar navigation and the command palette.
- **Exit transitions:** `GlassSheet`, `GlassPopover` and `CommandPalette` stay mounted for 160-215 ms with a `closing` class; the sheet caches its last content so it never blanks mid-exit.
- **Scroll edge:** the topbar sets `data-scrolled` after 10 px of scroll and increases saturation, border and shadow.
- **View Transition API:** creator detail opening is wrapped in `document.startViewTransition` where supported and motion is not reduced. This is a root crossfade, not a true shared-element morph.
- **Measured (headless Chrome, recording on):** average frame interval 7.4-8.8 ms, CLS at most 0.0016. See `docs/TEST_REPORT.md` Run 012 for limits.
