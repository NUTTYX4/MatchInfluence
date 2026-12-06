# CP-11 frontend control audit

| Area | What passed | Scope and remaining limits |
|---|---|---|
| App shell | Desktop sidebar collapse and expansion, mobile navigation, active lens, quick search and reset, command palette dismissal | Chrome CP-08/09 and isolated CP-11. Reset now removes the stale search query from the URL. |
| Campaigns | Live isolated creation requires explicit confirmation. Currency, saved-edit ownership and stale revisions passed backend regression. | Verified QA creation and editing were previously accepted at CP-10. The populated CP-11 browser pass is pending. |
| Discovery | Search and reset, platform and budget filters, follower sorting, recommended order, Table/Grid, pagination | Chrome isolated app. Pagination uses an expanded synthetic response. |
| Creator detail | Keyboard opens the creator, Shift+Tab stays in the mobile sheet, Escape closes and restores focus. | Chrome isolated app. |
| Shortlist | Toggle, pressed state, reload persistence and removal | Browser-local, Chrome isolated app. |
| Analytics | Score counts, platform bars, bar and creator tooltips, history, search, disabled export and exact CSV comparison | Isolated Chrome with actual fixture responses. The creator scatter tooltip uses a separate synthetic signal overlay. |
| Settings | Profile changes persist, oversized avatar rejected, platform toggles and motion/material preferences, sign-out rejection | Isolated Chrome. Uploading a valid profile image was untested. |
| Loading and recovery | Controlled matching failure shows a recovery action. Loading skeleton renders and retry succeeds. | First response intercepted, retry against actual isolated FastAPI. |
| Responsive and accessibility | 12 CP-11 discovery and analytics viewport checks and 36 CP-08 checks at six sizes. Focus trap and restoration passed. | Firefox and WebKit binaries were unavailable. Sampled contrast is limited to the surfaces below. |

Two interactive QA sign-in windows timed out, so CP-11 did not verify the populated browser journeys. The ranking comparison separately used the five existing campaigns and the populated catalogue with rollback.

[20 isolated control groups and viewport measurements](evidence/cp11/controls-isolated.json) · [Mobile sheet](evidence/cp11/mobile-sheet.png) · [Composited contrast samples](evidence/cp11/contrast-samples.json)
