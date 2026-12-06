# CP-11 matching evaluation

CP-10 baseline `9276b96` passed [GitHub Actions](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47647158420). The baseline rows use the last persisted CP-10 acceptance run. The revised comparison exercised the production orchestrator with the existing local catalogue and rolled back all writes. No Gemini calls were made.

Judgments use available biographies and tags. Relevant means direct topical evidence. Partially relevant means adjacent or mixed content. Irrelevant means evidence of a different topic. Insufficient evidence covers empty and non-specific profiles. Handles alone were insufficient. Precision at k has a fixed denominator, including unfilled ranks. Weak combines irrelevant and insufficient-evidence results. Coverage refers to the labeled union of before and after results. This is a five-campaign product sample.

| Campaign | Results before → after | P@5 | P@10 | P@15 | Relevant before → after / pooled | Weak before → after |
|---|---:|---:|---:|---:|---:|---:|
| Consumer Electronics | 15 → 10 | .20 → .40 | .20 → .60 | .27 → .40 | 4 → 6 / 6 | 7 → 0 |
| Fashion and Lifestyle | 15 → 1 | .00 → .00 | .00 → .00 | .00 → .00 | 0 → 0 / 0 | 14 → 0 |
| Food and Restaurants | 15 → 13 | .60 → .80 | .60 → .90 | .40 → .73 | 6 → 11 / 11 | 9 → 0 |
| Education and Technology | 15 → 15 | .00 → .00 | .00 → .00 | .00 → .00 | 0 → 0 / 0 | 5 → 1 |
| Travel and Lifestyle | 15 → 5 | .20 → .40 | .10 → .20 | .07 → .13 | 1 → 2 / 2 | 13 → 0 |

Weak results fell from 48/75 to 1/44. Required platform compliance remained 100%. The education residual describes children's educational products, with no evidence of beginner programming. Technical and career profiles were labeled partial. The fashion result describes fashion among several topics and lacks clear streetwear evidence. Geographic suitability remains unknown. [Pseudonymized judgments and ranks](evidence/cp11/matching-evaluation.json)

## Ranking and metrics

The old query combined current niche and audience with the original historic brief. The two current queries use confirmed niche alone and confirmed niche plus audience. MiniLM creator vectors use profile text built by `app/services/vector_sync.py` from platform, bio, tags and recent posts. The catalogue has 68 profiles with neither bio nor tags, 90 with both and 63 with bio alone. No recent posts are stored.

Topical words with cosine at least 0.24 qualify. Semantic-only cosine starts at 0.48. When the confirmed niche and audience cosine is at least 0.36, the niche cutoff is the greater of 0.27 or 0.08 below the strongest retrieved profile. This retained supporting consumer electronics matches that a flat 0.48 would exclude. Depths of 64 and 96 retained the same qualified profiles in the exploratory comparison. Depth 25 missed two education profiles. Runtime reads at least 64 neighbors or four times the requested count where index size allows. Orphans are excluded during PostgreSQL hydration.

Qualified candidates are ranked in bands of about 0.10 niche cosine, preserving the 45/30/15/10 composite weights within each band. Preferred platform is a tiebreaker and required platform is enforced. Deterministic explanations cite available evidence and disclose missing pricing or geographic support. Optional Gemini explanations have distinct provenance.

CPE divides a comparable price by average observed likes and comments per sampled post. Views are excluded. Actual zero interactions can produce a zero engagement rate, while the CPE remains unavailable. Legacy unknown sample sizes were preserved. The migration adds nullable sample size and explanation provenance fields. Missing audience data receives neutral weight. Follower counts remain an audience-size proxy.
