# CP-10 five-campaign acceptance

Chrome created all five campaigns through the running FastAPI-served frontend using the verified QA account and run marker `cp10-acceptance-v1`. Each brief returned genuine Gemini output. Each campaign persisted after confirmation, returned 15 matches, kept its ID after a saved edit, and returned 15 rematched creators. Analytics showed the current run. Each CSV contained 15 creator rows checked against the API, with unavailable Cost per Engagement (CPE) left blank. These figures capture the first live pass.

| Campaign | Campaign ID | INR before → after | Target reach | Platforms | IG / YT | Save and rematch |
|---|---|---:|---:|---|---:|---:|
| Consumer Electronics | `af96e172-a7f4-44d6-a477-520faa48359e` | 50,000 → 51,000 | 100,000 | Require Instagram or YouTube | 9 / 6 | 174 ms |
| Fashion and Lifestyle | `27c11d9c-a1e4-4d84-b9ae-c31545f74e49` | 30,000 → 31,000 | 75,000 | Prefer Instagram | 15 / 0 | 144 ms |
| Food and Restaurants | `432ff91f-b086-4b0a-b0ad-d397a88d5740` | 20,000 → 21,000 | 40,000 | Require Instagram or YouTube | 13 / 2 | 260 ms |
| Education and Technology | `45e6a77e-c9de-4633-abdd-9e3f74b8371f` | 100,000 → 101,000 | 200,000 | Prefer YouTube | 0 / 15 | 156 ms |
| Travel and Lifestyle | `e3dd031e-ed49-4d67-8353-900b3b3cfc37` | 25,000 → 26,000 | 60,000 | Any supported platform | 11 / 4 | 207 ms |

Travel kept audience, budget, currency and reach empty until confirmed. Test values were domestic travelers and families, INR 25,000 and 60,000 target reach. India and Bengaluru persist as geographic notes. Verified creator or audience geography is unavailable. The diagnostic found 25 eligible PostgreSQL candidates per topic. The live response exposes the 15 recommendations, with no internal candidate count.

Electronics returned trakintech and beebomco. The food campaign included thegreatindianfoodie, but ranked trakintech higher. Fashion and travel also returned weak topical results. The catalogue has sparse biographies and niche tags. All 75 rematched rows had unavailable pricing and an engagement field marked available. Engagement measurement quality, CPE, budget fit and unique reach remain unverified.

Run `node scripts/verify_cp10_campaigns.mjs` and sign in in the opened window. Set `CP10_RECHECK=1` to repeat saved edits, rematching and analytics with the existing markers. A first creation run can invoke inference only with explicit `CP10_LIVE_INFERENCE=1` and an authorized provider allowance.

## Final live recheck

The same five campaigns reached revision 3 with budgets of INR 52,000, 32,000, 22,000, 102,000 and 27,000 in the order above. The save and rematch times were 170, 119, 166, 165 and 158 ms. Each run returned the same platform distribution as the first pass. The browser verified displayed platform and pricing coverage against the matching responses, opened the run history, and checked every CSV again. The recheck reused the existing IDs and made zero additional inference calls. The read-only chart check subsequently verified nonzero plot surfaces, plotted points and platform bars for all five. The final screenshot shows the bars during their entrance animation. The first campaign also passed search and reset, Table/Grid switching, mobile creator details and 18 populated viewport checks across discovery, analytics and edit screens.

[Analytics before](evidence/cp10-local-acceptance/campaigns/01-analytics.png) · [Analytics after](evidence/cp10-local-acceptance/campaigns/01-analytics-after.png) · [Mobile creator details](evidence/cp10-local-acceptance/campaigns/01-mobile-detail.png)

[Original briefs, confirmed fields, matching runs and CSV assertions](evidence/cp10-local-acceptance/campaigns/results.json) · [Database inventory](CP10_DATABASE_INVENTORY.md) · [Endpoint matrix](CP10_ENDPOINT_MATRIX.md)
