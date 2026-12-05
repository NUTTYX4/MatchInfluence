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
        followers: int,
        following: int,
        likes: int,
        comments: int,
        has_engagement_metrics: bool = True,
    ) -> dict:
        safe_followers = max(int(followers or 0), 1)
        safe_following = max(int(following or 0), 1)
        ffr = round(safe_followers / safe_following, 2)

        if not has_engagement_metrics:
            return {
                "er": None,
                "clr": None,
                "ffr": ffr,
                "engagement_available": False,
            }

        safe_likes = max(int(likes or 0), 0)
        safe_comments = max(int(comments or 0), 0)
        er = ((safe_likes + safe_comments) / safe_followers) * 100.0
        clr = (safe_comments / safe_likes) if safe_likes > 0 else 0.0

        return {
            "er": round(er, 2),
            "clr": round(clr, 4),
            "ffr": ffr,
            "engagement_available": True,
        }

    @staticmethod
    def calculate_authenticity(
        er: Optional[float],
        clr: Optional[float],
        ffr: float,
        platform: str,
        engagement_available: bool = True,
    ) -> float:
        """
        Calculates Authenticity Score in [0.0, 1.0].
        When engagement metrics are unavailable, falls back to neutral 0.5 for ER/CLR
        components while preserving authority signal (FFR) so platforms without like/comment
        totals are not unfairly penalized as bots.
        """
        if ffr < 1.0:
            norm_ffr = 0.0
        elif ffr > 50.0:
            norm_ffr = 1.0
        else:
            norm_ffr = math.log10(ffr) / math.log10(50.0)

        if not engagement_available or er is None or clr is None:
            score = (0.50 * 0.5) + (0.30 * 0.5) + (0.20 * norm_ffr)
            return round(max(0.0, min(1.0, score)), 3)

        er_benchmark = 3.5 if (platform or "").lower() == "youtube" else 3.0
        # Guard against overflow in exp() for extreme values
        exponent = max(-20.0, min(20.0, -1.5 * (er - er_benchmark)))
        norm_er = 1.0 / (1.0 + math.exp(exponent))

        if clr < 0.01:
            norm_clr = 0.1
        elif clr > 0.15:
            norm_clr = 0.8
        else:
            norm_clr = (clr - 0.01) / 0.14

        authenticity_score = (0.50 * norm_er) + (0.30 * norm_clr) + (0.20 * norm_ffr)
        return round(max(0.0, min(1.0, authenticity_score)), 3)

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
        follower_count: int,
        avg_views: Optional[int],
        target_reach: int,
    ) -> tuple[bool, float]:
        effective_reach = max(int(follower_count or 0), int(avg_views or 0))
        if target_reach <= 0:
            return True, 1.0
        reach_fit = effective_reach >= target_reach
        reach_score = min(1.0, effective_reach / float(target_reach))
        return reach_fit, round(reach_score, 3)

    @staticmethod
    def calculate_cpe(
        price_per_post: Optional[float],
        follower_count: int,
        er_pct: Optional[float],
        avg_views: Optional[int] = None,
    ) -> Optional[float]:
        """
        Calculate Cost Per Engagement (CPE).
        Returns None if pricing is unavailable or expected engagements cannot be estimated.
        """
        if price_per_post is None or price_per_post <= 0:
            return None

        expected_engagements = 0.0
        if er_pct is not None and er_pct > 0 and follower_count > 0:
            expected_engagements = follower_count * (er_pct / 100.0)
        elif avg_views is not None and avg_views > 0:
            # Conservative view-based fallback when explicit likes/comments are absent
            expected_engagements = float(avg_views)

        if expected_engagements <= 0:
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
