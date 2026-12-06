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
