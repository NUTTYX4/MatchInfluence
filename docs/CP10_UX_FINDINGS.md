# CP-10 UX findings

| Finding | Confirmed evidence | Customer impact |
|---|---|---|
| Edit Brief does not address a saved campaign | Discover Creators navigates to the create route. OpenAPI has no update operation for a saved campaign. | The action can lead to entering a duplicate instead of persisting edits. |
| Reporting currency changes a symbol | Campaign stores a numeric budget and creator stores a numeric price. Views format those numbers using a browser preference. | A displayed symbol can imply the wrong unit and cannot establish comparable prices. |
| Match results incomplete despite healthy readiness | Chroma metadata contains no IDs from the 221 existing creator records. | Matching can return no creators even though the catalogue exists. |
| Platform and location intent lack structured campaign fields | The running create/update contract has create-only niche, audience, numeric budget and reach fields; no campaign platform or region filter is enforced by matching. | Teams can express intent, but those phrases do not guarantee platform or geographic constraints. |
| Analytics exports are generated in the browser | Analytics fetches campaign data; CSV is assembled client-side. | Export must be compared against a real matched run before acceptance. |

The completed CP-09 sidebar refinement remains the baseline. Final visual and control-by-control acceptance with populated match results belongs to the five-campaign run. [Inventory](CP10_DATABASE_INVENTORY.md) · [Campaign acceptance](CP10_CAMPAIGN_ACCEPTANCE.md)

## CP-10 follow-up · 2026-12-06

## Verified input correction

The incomplete draft initially carried a prefilled budget of 5000 and target reach of 150000. The failing browser fixture reproduced those defaults. The form now starts blank, clears missing values when an extraction returns them, requires confirmation again after edits and blocks re-entrant saves while a request is pending. Reset clears both numeric fields. The fixture uses an intercepted provider response.
