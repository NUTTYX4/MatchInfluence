"""
Experimental budget-constrained multi-creator shortlist optimizer (CP-11C).

Design guarantees:
- Uses integer minor monetary units (e.g., cents / paise) to prevent float drift.
- Includes ONLY verified, current, same-currency creator rates matching required
  platforms and deliverable compatibility. Unknown-rate creators are excluded from
  automated optimization and returned separately as `excluded_unpriced`.
- Does NOT discard individually dominated creators prematurely because lower-cost
  creators can still combine into a globally optimal multi-creator shortlist.
- Summed relevance scores are an explicit ranking objective, NOT measured campaign ROI.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from itertools import combinations
from math import gcd
from typing import Iterable, Optional, Sequence


@dataclass(frozen=True)
class ShortlistCandidate:
    creator_id: str
    platform: str
    relevance_score: int  # Integer 0..1000 scaled relevance score
    rate_minor: Optional[int]  # Integer minor units (cents/paise); None if unknown
    currency: Optional[str]
    deliverables: tuple[str, ...] = ("post",)
    rate_verified: bool = True
    rate_expires_at: Optional[datetime] = None


@dataclass(frozen=True)
class ShortlistOptimizationResult:
    selected_ids: tuple[str, ...]
    total_cost_minor: int
    total_relevance_score: int
    budget_minor: int
    currency: str
    eligible_count: int
    excluded_unpriced_ids: tuple[str, ...]
    excluded_ineligible_ids: tuple[str, ...]
    method: str


def filter_eligible_candidates(
    candidates: Iterable[ShortlistCandidate],
    *,
    currency: str,
    required_platforms: Optional[set[str]] = None,
    required_deliverable: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[list[ShortlistCandidate], list[str], list[str]]:
    ts = now or datetime.now(timezone.utc)
    norm_currency = currency.strip().upper()
    norm_platforms = {p.strip().lower() for p in required_platforms} if required_platforms else None
    norm_deliv = required_deliverable.strip().lower() if required_deliverable else None

    eligible: list[ShortlistCandidate] = []
    excluded_unpriced: list[str] = []
    excluded_ineligible: list[str] = []

    for c in candidates:
        if c.rate_minor is None or c.rate_minor <= 0 or not c.rate_verified or not c.currency:
            excluded_unpriced.append(c.creator_id)
            continue
        if c.currency.strip().upper() != norm_currency:
            excluded_ineligible.append(c.creator_id)
            continue
        if c.rate_expires_at is not None and c.rate_expires_at < ts:
            excluded_ineligible.append(c.creator_id)
            continue
        if norm_platforms and c.platform.strip().lower() not in norm_platforms:
            excluded_ineligible.append(c.creator_id)
            continue
        if norm_deliv and norm_deliv not in {d.strip().lower() for d in c.deliverables}:
            excluded_ineligible.append(c.creator_id)
            continue
        eligible.append(c)

    # Deterministic tie-breaking order
    eligible.sort(key=lambda c: (-c.relevance_score, c.rate_minor or 0, c.creator_id))
    return eligible, excluded_unpriced, excluded_ineligible


def optimize_shortlist_dp(
    candidates: Sequence[ShortlistCandidate],
    *,
    budget_minor: int,
    currency: str,
    max_creators: int = 5,
    required_platforms: Optional[set[str]] = None,
    required_deliverable: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ShortlistOptimizationResult:
    """
    Exact bounded multi-creator optimizer using GCD-scaled integer dynamic programming.
    Maximizes (total_relevance_score, -total_cost_minor, -len(selected)) subject to:
      sum(rate_minor) <= budget_minor and len(selected) <= max_creators.
    """
    if budget_minor <= 0 or max_creators <= 0:
        return ShortlistOptimizationResult(
            selected_ids=(),
            total_cost_minor=0,
            total_relevance_score=0,
            budget_minor=max(0, budget_minor),
            currency=currency.strip().upper(),
            eligible_count=0,
            excluded_unpriced_ids=tuple(c.creator_id for c in candidates if c.rate_minor is None),
            excluded_ineligible_ids=(),
            method="exact_dp",
        )

    eligible, unpriced, ineligible = filter_eligible_candidates(
        candidates,
        currency=currency,
        required_platforms=required_platforms,
        required_deliverable=required_deliverable,
        now=now,
    )
    # Only candidates individually within total budget can be part of any feasible subset
    feasible = [c for c in eligible if (c.rate_minor or 0) <= budget_minor]
    if not feasible:
        return ShortlistOptimizationResult(
            selected_ids=(),
            total_cost_minor=0,
            total_relevance_score=0,
            budget_minor=budget_minor,
            currency=currency.strip().upper(),
            eligible_count=len(eligible),
            excluded_unpriced_ids=tuple(unpriced),
            excluded_ineligible_ids=tuple(ineligible),
            method="exact_dp",
        )

    # Exact GCD scaling shrinks DP state space without losing integer exactness
    step = budget_minor
    for c in feasible:
        step = gcd(step, c.rate_minor or 0)
    step = max(1, step)

    scaled_budget = budget_minor // step
    scaled_costs = tuple((c.rate_minor or 0) // step for c in feasible)
    scores = tuple(c.relevance_score for c in feasible)
    n = len(feasible)
    cap_k = min(max_creators, n)

    # If scaled_budget is large (> 2500), fall back to exact branch-and-bound with upper-bound pruning
    if scaled_budget <= 2500:
        # dp[k][b] = (best_score, neg_cost, selected_indices_tuple)
        neg_inf = -10**12
        dp: list[list[tuple[int, int, tuple[int, ...]]]] = [
            [(neg_inf, 0, ()) for _ in range(scaled_budget + 1)] for _ in range(cap_k + 1)
        ]
        dp[0][0] = (0, 0, ())

        for idx in range(n):
            c_cost = scaled_costs[idx]
            c_score = scores[idx]
            for k in range(min(cap_k, idx + 1), 0, -1):
                prev_row = dp[k - 1]
                cur_row = dp[k]
                for b in range(scaled_budget, c_cost - 1, -1):
                    p_score, p_neg_cost, p_picks = prev_row[b - c_cost]
                    if p_score == neg_inf:
                        continue
                    cand_score = p_score + c_score
                    cand_neg_cost = p_neg_cost - c_cost
                    cur_score, cur_neg_cost, cur_picks = cur_row[b]
                    if (cand_score, cand_neg_cost, -len(p_picks) - 1) > (cur_score, cur_neg_cost, -len(cur_picks)):
                        cur_row[b] = (cand_score, cand_neg_cost, p_picks + (idx,))

        best_val = (0, 0, 0, ())  # (score, neg_cost, neg_len, picks)
        for k in range(1, cap_k + 1):
            for b in range(scaled_budget + 1):
                sc, neg_c, picks = dp[k][b]
                if sc == neg_inf:
                    continue
                cand = (sc, neg_c, -len(picks), picks)
                if cand > best_val:
                    best_val = cand

        chosen_indices = best_val[3]
        method = "exact_dp"
    else:
        # Exact memoized branch-and-bound for arbitrary unaligned integer budgets
        @lru_cache(maxsize=None)
        def solve(idx: int, slots: int, rem: int) -> tuple[int, int, tuple[int, ...]]:
            if idx == n or slots == 0 or rem <= 0:
                return (0, 0, ())
            best = solve(idx + 1, slots, rem)
            cost = feasible[idx].rate_minor or 0
            if cost <= rem:
                sub_s, sub_nc, sub_p = solve(idx + 1, slots - 1, rem - cost)
                cand = (sub_s + scores[idx], sub_nc - cost, (idx,) + sub_p)
                if (cand[0], cand[1], -len(cand[2])) > (best[0], best[1], -len(best[2])):
                    best = cand
            return best

        _, _, chosen_indices = solve(0, cap_k, budget_minor)
        method = "exact_memoized_bnb"

    chosen = [feasible[i] for i in chosen_indices]
    return ShortlistOptimizationResult(
        selected_ids=tuple(c.creator_id for c in chosen),
        total_cost_minor=sum(c.rate_minor or 0 for c in chosen),
        total_relevance_score=sum(c.relevance_score for c in chosen),
        budget_minor=budget_minor,
        currency=currency.strip().upper(),
        eligible_count=len(eligible),
        excluded_unpriced_ids=tuple(unpriced),
        excluded_ineligible_ids=tuple(ineligible),
        method=method,
    )


def optimize_shortlist_bruteforce(
    candidates: Sequence[ShortlistCandidate],
    *,
    budget_minor: int,
    currency: str,
    max_creators: int = 5,
    required_platforms: Optional[set[str]] = None,
    required_deliverable: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ShortlistOptimizationResult:
    """Exact brute-force reference oracle for validating `optimize_shortlist_dp` on small N."""
    eligible, unpriced, ineligible = filter_eligible_candidates(
        candidates,
        currency=currency,
        required_platforms=required_platforms,
        required_deliverable=required_deliverable,
        now=now,
    )
    best_group: tuple[ShortlistCandidate, ...] = ()
    best_key = (0, 0, 0)
    for k in range(1, min(max_creators, len(eligible)) + 1):
        for group in combinations(eligible, k):
            cost = sum(c.rate_minor or 0 for c in group)
            if cost > budget_minor:
                continue
            score = sum(c.relevance_score for c in group)
            key = (score, -cost, -len(group))
            if key > best_key:
                best_key = key
                best_group = group

    return ShortlistOptimizationResult(
        selected_ids=tuple(c.creator_id for c in best_group),
        total_cost_minor=sum(c.rate_minor or 0 for c in best_group),
        total_relevance_score=sum(c.relevance_score for c in best_group),
        budget_minor=budget_minor,
        currency=currency.strip().upper(),
        eligible_count=len(eligible),
        excluded_unpriced_ids=tuple(unpriced),
        excluded_ineligible_ids=tuple(ineligible),
        method="bruteforce_oracle",
    )
