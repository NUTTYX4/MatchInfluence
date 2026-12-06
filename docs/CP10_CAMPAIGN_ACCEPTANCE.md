# CP-10 five-campaign acceptance

The verified QA account had zero existing campaigns during CP-10A. No new campaigns were created during the read-only checkpoint. Creation and matching remain pending because zero indexed IDs join to the creator pool and campaign currency is not persisted. Live inference needs selection and approval of a functioning provider. The evidence table must distinguish a manually confirmed draft, provider output and fallback.

| Campaign | Requested budget | Target | Requested source/platform or niche | Created | Matched | Analytics/CSV |
|---|---|---|---|---|---|---|
| Consumer electronics | INR 50,000 | 100,000 | India, tech/gadgets/student, YouTube and Instagram | Pending | Blocked by vectors | Pending |
| Fashion and lifestyle | INR 30,000 | 75,000 | Instagram, fashion/lifestyle | Pending | Blocked by vectors | Pending |
| Food and restaurants | INR 20,000 | 40,000 | Bengaluru, food/local, Instagram and YouTube | Pending | Blocked by vectors | Pending |
| Education and technology | INR 100,000 | 200,000 | YouTube, education/technology | Pending | Blocked by vectors | Pending |
| Incomplete travel | Omitted | Omitted | Travel/lifestyle, audience incomplete | Pending | Blocked by vectors | Pending |

Create and edit via the frontend after the prerequisites are addressed. Persist a test-run tag without replacing unrelated QA campaigns. Platform and location are phrases in the brief. The current campaign contract has no dedicated fields for these requirements and the matching endpoint takes no location or platform constraint. Discovery includes display filters.

[Data inventory](CP10_DATABASE_INVENTORY.md) · [Endpoint matrix](CP10_ENDPOINT_MATRIX.md)

## CP-10 follow-up · 2026-12-06

## Prerequisite progress

Additive vector repair resolved the initial creator-ID blocker. The five topics now each retrieve 25 real creator UUIDs in a read-only candidate probe. This proves index coverage only. Campaign creation, confirmed budget units, editing, scoped match runs, analytics and CSV remain unexecuted. The single authorized Gemini request used the incomplete travel example. It kept budget, reach and currency missing but inferred audience. The frontend fixture independently confirmed blank required inputs and explicit confirmation after changes. [Topic probes](evidence/cp10-local-acceptance/vector-probes.json) · [Gemini probe](evidence/cp10-local-acceptance/gemini-inference.json)
