import asyncio
import logging
import uuid
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_chroma_collection
from app.models.campaign import Campaign, MatchResult, MatchRun
from app.models.influencer import Influencer
from app.services.ai import AIEngine
from app.services.llm import generate_explanation
from app.services.scoring import ScoringEngine

logger = logging.getLogger(__name__)


def _serialize_match_result(mr: MatchResult, inf: Influencer) -> dict:
    return {
        "rank": mr.rank,
        "influencer_id": str(inf.id),
        "username": inf.username,
        "platform": inf.platform,
        "follower_count": inf.follower_count,
        "engagement_rate": inf.engagement_rate,
        "composite_score": int(round(mr.composite_score)),
        "semantic_score": int(round(mr.semantic_score)) if mr.semantic_score is not None else 0,
        "authenticity_score": int(round(mr.authenticity_score)) if mr.authenticity_score is not None else 0,
        "cpe": mr.cpe,
        "price_per_post": inf.price_per_post,
        "budget_fit": mr.budget_fit,
        "reach_fit": mr.reach_fit,
        "pricing_available": bool(mr.pricing_available),
        "engagement_available": bool(mr.engagement_available),
        "explanation": mr.explanation,
    }


class MatchingOrchestrator:
    @staticmethod
    async def find_best_matches(
        db: AsyncSession,
        request,
        current_user_id: uuid.UUID,
    ) -> Tuple[uuid.UUID, List[dict]]:
        """
        Deterministic, idempotent campaign-to-influencer matching pipeline:
        1. Verify campaign ownership.
        2. Check idempotency_key for existing MatchRun.
        3. Embed brief and query ChromaDB (gracefully handles empty store and stale IDs).
        4. Hydrate from PostgreSQL and compute deterministic scores (including budget & reach).
        5. Optionally attach bounded-concurrency LLM explanations (never fails ranking).
        6. Persist MatchRun + MatchResult rows atomically.
        """
        campaign_res = await db.execute(
            select(Campaign).where(
                Campaign.id == request.campaign_id,
                Campaign.owner_id == current_user_id,
            )
        )
        db_campaign = campaign_res.scalar_one_or_none()
        if not db_campaign:
            raise LookupError("Campaign not found.")

        # Idempotency check
        idempotency_key: Optional[str] = getattr(request, "idempotency_key", None)
        if idempotency_key:
            existing_run_res = await db.execute(
                select(MatchRun)
                .where(
                    MatchRun.campaign_id == db_campaign.id,
                    MatchRun.idempotency_key == idempotency_key,
                )
                .options(selectinload(MatchRun.results).selectinload(MatchResult.influencer))
            )
            existing_run = existing_run_res.scalar_one_or_none()
            if existing_run:
                ordered = sorted(existing_run.results, key=lambda r: r.rank)
                return existing_run.id, [
                    _serialize_match_result(r, r.influencer)
                    for r in ordered
                    if r.influencer is not None
                ]

        brief_text = (db_campaign.brief_text or f"Niche: {db_campaign.niche}. Audience: {db_campaign.audience}.").strip()
        col = get_chroma_collection()
        total_vectors = col.count()

        match_run = MatchRun(
            id=uuid.uuid4(),
            campaign_id=db_campaign.id,
            owner_id=current_user_id,
            idempotency_key=idempotency_key,
            num_requested=request.num_results,
            matches_found=0,
        )

        if total_vectors == 0:
            db.add(match_run)
            await db.commit()
            return match_run.id, []

        query_vector = await AIEngine.get_embedding(brief_text)
        fetch_k = min(total_vectors, max(request.num_results * 3, 25))
        chroma_results = col.query(query_embeddings=[query_vector], n_results=fetch_k)

        ids_list = (chroma_results.get("ids") or [[]])[0]
        distances_list = (chroma_results.get("distances") or [[]])[0]
        if not ids_list:
            db.add(match_run)
            await db.commit()
            return match_run.id, []

        # Parse valid UUIDs and ignore corrupted/stale entries
        valid_pairs: List[Tuple[uuid.UUID, float]] = []
        for raw_id, dist in zip(ids_list, distances_list):
            try:
                valid_pairs.append((uuid.UUID(str(raw_id)), float(dist)))
            except (ValueError, TypeError):
                logger.warning("Skipping invalid UUID in ChromaDB: %s", raw_id)

        if not valid_pairs:
            db.add(match_run)
            await db.commit()
            return match_run.id, []

        matched_uuids = [pair[0] for pair in valid_pairs]
        inf_res = await db.execute(select(Influencer).where(Influencer.id.in_(matched_uuids)))
        influencers_map = {inf.id: inf for inf in inf_res.scalars().all()}

        strict_budget = bool(getattr(request, "strict_budget", False))
        scored_candidates: List[dict] = []

        for inf_uuid, distance in valid_pairs:
            inf = influencers_map.get(inf_uuid)
            if inf is None:
                # Stale vector reference in ChromaDB (deleted from PostgreSQL)
                continue

            semantic_score = ScoringEngine.normalize_cosine_distance(distance)
            metrics = ScoringEngine.calculate_metrics(
                followers=inf.follower_count,
                following=inf.following_count,
                likes=inf.total_likes,
                comments=inf.total_comments,
                has_engagement_metrics=bool(inf.has_engagement_metrics),
            )
            auth_score = ScoringEngine.calculate_authenticity(
                er=metrics["er"],
                clr=metrics["clr"],
                ffr=metrics["ffr"],
                platform=inf.platform,
                engagement_available=metrics["engagement_available"],
            )
            budget_fit, budget_score = ScoringEngine.evaluate_budget_fit(
                inf.price_per_post, db_campaign.budget
            )
            if strict_budget and budget_fit is False:
                continue

            reach_fit, reach_score = ScoringEngine.evaluate_reach_fit(
                inf.follower_count, inf.avg_views, db_campaign.target_reach
            )
            composite_fit = ScoringEngine.calculate_composite_fit(
                semantic_score=semantic_score,
                authenticity_score=auth_score,
                budget_score=budget_score,
                reach_score=reach_score,
            )
            cpe = ScoringEngine.calculate_cpe(
                price_per_post=inf.price_per_post,
                follower_count=inf.follower_count,
                er_pct=metrics["er"],
                avg_views=inf.avg_views,
            )

            scored_candidates.append(
                {
                    "inf": inf,
                    "metrics": metrics,
                    "semantic_score": semantic_score,
                    "auth_score": auth_score,
                    "composite_fit": composite_fit,
                    "cpe": cpe,
                    "budget_fit": budget_fit,
                    "reach_fit": reach_fit,
                    "pricing_available": bool(inf.price_per_post is not None and inf.price_per_post > 0),
                    "engagement_available": metrics["engagement_available"],
                }
            )

        # Deterministic sort: highest composite score, then semantic, then username tie-breaker
        scored_candidates.sort(
            key=lambda c: (-c["composite_fit"], -c["semantic_score"], c["inf"].username)
        )
        top_candidates = scored_candidates[: request.num_results]

        # Optional bounded-concurrency LLM rationales
        include_explanations = bool(getattr(request, "include_explanations", True))
        if include_explanations and top_candidates:
            tasks = [
                generate_explanation(
                    campaign_context=brief_text,
                    influencer_data={
                        "username": c["inf"].username,
                        "platform": c["inf"].platform,
                        "bio": c["inf"].bio,
                        "niche_tags": c["inf"].niche_tags,
                    },
                    fit_score=c["composite_fit"],
                )
                for c in top_candidates
            ]
            raw_explanations = await asyncio.gather(*tasks, return_exceptions=True)
            explanations: List[Optional[str]] = [
                None if isinstance(e, Exception) else e for e in raw_explanations
            ]
        else:
            explanations = [None] * len(top_candidates)

        match_run.matches_found = len(top_candidates)
        db.add(match_run)
        await db.flush()

        final_payload: List[dict] = []
        for idx, candidate in enumerate(top_candidates):
            rank = idx + 1
            inf = candidate["inf"]
            db_match = MatchResult(
                id=uuid.uuid4(),
                match_run_id=match_run.id,
                campaign_id=db_campaign.id,
                influencer_id=inf.id,
                rank=rank,
                semantic_score=round(candidate["semantic_score"] * 100.0, 2),
                authenticity_score=round(candidate["auth_score"] * 100.0, 2),
                composite_score=round(candidate["composite_fit"] * 100.0, 2),
                cpe=candidate["cpe"],
                budget_fit=candidate["budget_fit"],
                reach_fit=candidate["reach_fit"],
                pricing_available=candidate["pricing_available"],
                engagement_available=candidate["engagement_available"],
                explanation=explanations[idx],
            )
            db.add(db_match)
            final_payload.append(_serialize_match_result(db_match, inf))

        await db.commit()
        return match_run.id, final_payload
