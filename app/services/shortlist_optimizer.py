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


MAX_OPTIMIZER_CREATORS = 100
MAX_SUBSET_SIZE = 10
MAX_DP_STATES = 250_000
MAX_BNB_NODES = 100_000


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
    allowed_platforms: Optional[set[str]] = None,
    mandatory_platforms: Optional[set[str]] = None,
    required_deliverable: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ShortlistOptimizationResult:
    """
    Exact bounded multi-creator optimizer using GCD-scaled integer dynamic programming
    with bounded branch-and-bound fallback.

    - `allowed_platforms` (alias `required_platforms`): filter restricting eligible creators to these platforms.
    - `mandatory_platforms`: coverage constraint requiring at least one selected creator per platform.
    - Rejects duplicate `creator_id` entries and enforces `MAX_OPTIMIZER_CREATORS` / `MAX_SUBSET_SIZE`.
    - Summed relevance scores are an explicit ranking objective, NOT measured campaign ROI.
    """
    seen_ids: set[str] = set()
    for c in candidates:
        if c.creator_id in seen_ids:
            raise ValueError(f"Duplicate creator_id in shortlist candidates: '{c.creator_id}'.")
        seen_ids.add(c.creator_id)

    if len(candidates) > MAX_OPTIMIZER_CREATORS:
        raise ValueError(
            f"Candidate pool size {len(candidates)} exceeds MAX_OPTIMIZER_CREATORS ({MAX_OPTIMIZER_CREATORS})."
        )
    if max_creators > MAX_SUBSET_SIZE:
        raise ValueError(f"max_creators {max_creators} exceeds MAX_SUBSET_SIZE ({MAX_SUBSET_SIZE}).")

    eff_allowed = allowed_platforms if allowed_platforms is not None else required_platforms
    norm_mandatory = frozenset(p.strip().lower() for p in (mandatory_platforms or set()) if p.strip())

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
        required_platforms=eff_allowed,
        required_deliverable=required_deliverable,
        now=now,
    )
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

    step = budget_minor
    for c in feasible:
        step = gcd(step, c.rate_minor or 0)
    step = max(1, step)

    scaled_budget = budget_minor // step
    scaled_costs = tuple((c.rate_minor or 0) // step for c in feasible)
    scores = tuple(c.relevance_score for c in feasible)
    n = len(feasible)
    cap_k = min(max_creators, n)

    can_use_dp = (not norm_mandatory) and ((cap_k + 1) * (scaled_budget + 1) <= MAX_DP_STATES)

    if can_use_dp:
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

        best_val = (0, 0, 0, ())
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
        order = sorted(range(n), key=lambda i: (-scores[i], feasible[i].rate_minor or 0))
        ordered_cands = [feasible[i] for i in order]
        ordered_costs = [c.rate_minor or 0 for c in ordered_cands]
        ordered_scores = [c.relevance_score for c in ordered_cands]
        ordered_plats = [c.platform.strip().lower() for c in ordered_cands]

        best_key = (0, 0, 0)
        best_picks: tuple[int, ...] = ()
        nodes_visited = 0
        truncated = False

        def _upper_bound(start: int, slots: int) -> int:
            return sum(ordered_scores[start : min(n, start + slots)])

        def _dfs(
            idx: int,
            slots: int,
            rem_budget: int,
            cur_score: int,
            cur_cost: int,
            covered: frozenset[str],
            picks: tuple[int, ...],
        ) -> None:
            nonlocal best_key, best_picks, nodes_visited, truncated
            nodes_visited += 1
            if nodes_visited > MAX_BNB_NODES:
                truncated = True
                return

            if picks and norm_mandatory.issubset(covered):
                key = (cur_score, -cur_cost, -len(picks))
                if key > best_key:
                    best_key = key
                    best_picks = picks

            if idx >= n or slots <= 0 or rem_budget <= 0:
                return
            if cur_score + _upper_bound(idx, slots) < best_key[0]:
                return
            if len(norm_mandatory - covered) > slots:
                return

            cost = ordered_costs[idx]
            if cost <= rem_budget:
                _dfs(
                    idx + 1,
                    slots - 1,
                    rem_budget - cost,
                    cur_score + ordered_scores[idx],
                    cur_cost + cost,
                    covered | {ordered_plats[idx]},
                    picks + (order[idx],),
                )
            if not truncated:
                _dfs(idx + 1, slots, rem_budget, cur_score, cur_cost, covered, picks)

        _dfs(0, cap_k, budget_minor, 0, 0, frozenset(), ())
        chosen_indices = best_picks
        method = "bounded_bnb" if truncated else "exact_bnb"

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
