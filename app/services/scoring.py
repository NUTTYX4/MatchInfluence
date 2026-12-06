import math
from typing import Optional


class ScoringEngine:
    """
    Deterministic influencer scoring and campaign constraint evaluator.

    Scoring Conventions:
    - Engagement rate (`er`) is standardized as a percentage (e.g., 3.5 means 3.5%).
    - Missing engagement metrics (e.g., YouTube channel-level stats without likes/comments)
      are represented explicitly as None and receive neutral component weight rather than
      being penalized as 0% bot engagement.
    - Missing creator pricing (`price_per_post` is None or <= 0) is represented explicitly
      as `cpe=None`, `budget_fit=None` — NEVER treated as free (`0.0`).
    """

    @staticmethod
    def normalize_cosine_distance(distance: float) -> float:
        """Convert ChromaDB cosine distance [0.0, 2.0] into bounded similarity [0.0, 1.0]."""
        if not math.isfinite(distance):
            return 0.0
        clamped = max(0.0, min(2.0, float(distance)))
        return round(1.0 - (clamped / 2.0), 4)

    @staticmethod
    def calculate_metrics(
        followers: Optional[int],
        following: Optional[int],
        likes: Optional[int],
        comments: Optional[int],
        has_engagement_metrics: bool = True,
        sample_size: Optional[int] = None,
    ) -> dict:
        ffr = round(followers / following, 2) if followers and followers > 0 and following and following > 0 else None
        complete = (
            has_engagement_metrics and sample_size is not None and sample_size > 0
            and likes is not None and likes >= 0 and comments is not None and comments >= 0
        )
        expected = (likes + comments) / sample_size if complete else None
        return {
            "er": round(expected / followers * 100, 4) if expected is not None and followers and followers > 0 else None,
            "clr": round(comments / likes, 4) if complete and likes > 0 else None,
            "ffr": ffr,
            "expected_engagements": expected,
            "engagement_available": complete,
        }

    @staticmethod
    def calculate_authenticity(
        er: Optional[float],
        clr: Optional[float],
        ffr: Optional[float],
        platform: str,
        engagement_available: bool = True,
    ) -> float:
        """Estimate a heuristic signal, with neutral weight for unobserved inputs."""
        norm_ffr = 0.5 if ffr is None else math.log10(max(1.0, min(50.0, ffr))) / math.log10(50.0)
        norm_er = 0.5
        if engagement_available and er is not None:
            benchmark = 3.5 if (platform or "").lower() == "youtube" else 3.0
            exponent = max(-20.0, min(20.0, -1.5 * (er - benchmark)))
            norm_er = 1.0 / (1.0 + math.exp(exponent))

        norm_clr = 0.5
        if engagement_available and clr is not None:
            if clr < 0.01:
                norm_clr = 0.1
            elif clr > 0.15:
                norm_clr = 0.8
            else:
                norm_clr = (clr - 0.01) / 0.14
        return round(0.50 * norm_er + 0.30 * norm_clr + 0.20 * norm_ffr, 3)

    @staticmethod
    def evaluate_budget_fit(
        price_per_post: Optional[float],
        campaign_budget: float,
    ) -> tuple[Optional[bool], float]:
        """
        Evaluate whether creator price fits campaign budget.
        Returns (budget_fit, budget_score_0_to_1).
        Missing pricing returns (None, 0.5) — never treated as free.
        """
        if price_per_post is None or price_per_post <= 0:
            return None, 0.5
        if campaign_budget <= 0:
            return False, 0.0
        if price_per_post <= campaign_budget:
            return True, 1.0
        overage_ratio = (price_per_post - campaign_budget) / campaign_budget
        return False, round(max(0.0, 1.0 - min(overage_ratio, 1.0)), 3)

    @staticmethod
    def evaluate_reach_fit(
        follower_count: Optional[int],
        target_reach: int,
    ) -> tuple[Optional[bool], float]:
        """Compare audience size to the target as a proxy for suitability."""
        if target_reach <= 0:
            return True, 1.0
        if follower_count is None or follower_count <= 0:
            return None, 0.5
        return follower_count >= target_reach, round(min(1.0, follower_count / target_reach), 3)

    @staticmethod
    def calculate_cpe(price_per_post: Optional[float], expected_engagements: Optional[float]) -> Optional[float]:
        """Divide a comparable price by observed average interactions per sampled post."""
        if price_per_post is None or not math.isfinite(price_per_post) or price_per_post <= 0:
            return None
        if expected_engagements is None or not math.isfinite(expected_engagements) or expected_engagements <= 0:
            return None
        return round(price_per_post / expected_engagements, 4)

    @staticmethod
    def calculate_composite_fit(
        semantic_score: float,
        authenticity_score: float,
        budget_score: float = 0.5,
        reach_score: float = 0.5,
    ) -> float:
        """
        Documented deterministic composite score:
        0.45 * Semantic + 0.30 * Authenticity + 0.15 * Reach + 0.10 * Budget
        """
        fit = (
            (0.45 * semantic_score)
            + (0.30 * authenticity_score)
            + (0.15 * reach_score)
            + (0.10 * budget_score)
        )
        return round(max(0.0, min(1.0, fit)), 3)
