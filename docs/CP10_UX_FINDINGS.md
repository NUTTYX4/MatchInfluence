# CP-10 UX findings

| Finding | Change or outcome | Evidence |
|---|---|---|
| Edit Brief opened a blank create form | Discover Creators and My Campaigns open the saved campaign. Confirmation saves under the same ID and triggers a fresh match. | Five live edits and rematches |
| A display preference changed the monetary symbol | Monetary displays use stored units. Historical unknown currencies stay unknown. | Isolated currency regression and five live CSV exports |
| Platform and geography appeared only in the brief | Required and preferred platforms are explicit. Location is stored as a note with a disclosure. | Live platform preferences and isolated filtering regression |
| Pricing absence limited analytics | Available coverage, platform distribution, combined audience context and run history are shown. | Five live rechecks compared platform counts and price coverage to responses |
| Missing travel inputs appeared as default numbers | Missing input stays blank until explicitly entered. Re-entrant form submissions are guarded. | Live travel brief and browser fixture |
| Sidebar motion needed regression coverage | Expanded, collapsed and mobile states retain the lens without the dark indicator. | CP-09 browser regression |

The first live run checked discovery, analytics and edit screens at all six sizes in Chrome. The isolated CP-08 suite also exercised sidebar and auth motion, command palette, creator drawer, mobile sheet and material preferences. Firefox, WebKit and composited contrast remain open.

[Populated browser evidence](evidence/cp10-local-acceptance/campaigns/) · [Campaign acceptance](CP10_CAMPAIGN_ACCEPTANCE.md)

The populated recheck reproduced a transient horizontal overflow at 320 px during chart resizing. Constraining the chart and selector widths fixed the fixture reproduction and passed the six-size live recheck. [Before](evidence/cp10-local-acceptance/campaigns/01-analytics.png) | [After](evidence/cp10-local-acceptance/campaigns/01-analytics-after.png)
