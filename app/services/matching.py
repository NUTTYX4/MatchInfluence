import asyncio
import hashlib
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
from app.services.llm import generate_explanations
from app.services.relevance import profile_relevance
from app.services.scoring import ScoringEngine

logger = logging.getLogger(__name__)


def campaign_query(campaign: Campaign) -> str:
    return f"Niche: {campaign.niche}. Audience: {campaign.audience}."


def _profile_explanation(candidate: dict, campaign: Campaign, platforms: set[str]) -> str:
    creator = candidate["inf"]
    terms = candidate["topics"]
    points = [
        f"Campaign terms found in the profile: {', '.join(terms)}."
        if terms else "Profile text is semantically similar to the confirmed campaign niche."
    ]
    if creator.platform.lower() in platforms:
        platform_type = "required" if campaign.platform_mode == "required" else "preferred"
        points.append(f"Listed on a {platform_type} platform.")
    if creator.follower_count > 0:
        points.append(f"Recorded audience size: {creator.follower_count:,} followers or subscribers.")
    if not candidate["pricing_available"]:
        points.append("Creator pricing is unavailable.")
    elif candidate["budget_fit"] is None:
        points.append("No comparable price in the campaign currency.")
    if campaign.location:
        points.append("Geographic suitability is unverified.")
    return " ".join(points)


def _serialize_match_result(mr: MatchResult, inf: Influencer) -> dict:
    engagement_known = bool(inf.engagement_sample_size and mr.engagement_available)
    authenticity_known = engagement_known or (inf.follower_count > 0 and inf.following_count > 0)
    return {
        "rank": mr.rank,
        "influencer_id": str(inf.id),
        "username": inf.username,
        "platform": inf.platform,
        "follower_count": inf.follower_count,
        "engagement_rate": inf.engagement_rate if engagement_known else None,
        "composite_score": int(round(mr.composite_score)),
        "semantic_score": int(round(mr.semantic_score)) if mr.semantic_score is not None else 0,
        "authenticity_score": int(round(mr.authenticity_score)) if authenticity_known and mr.authenticity_score is not None else None,
        "cpe": mr.cpe if engagement_known else None,
        "price_per_post": inf.price_per_post if mr.pricing_available else None,
        "price_currency": inf.price_currency if mr.pricing_available else None,
        "budget_fit": mr.budget_fit,
        "reach_fit": mr.reach_fit,
        "pricing_available": bool(mr.pricing_available),
        "engagement_available": engagement_known,
        "explanation": mr.explanation,
        "explanation_source": mr.explanation_source,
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
            ).with_for_update()
        )
        db_campaign = campaign_res.scalar_one_or_none()
        if not db_campaign:
            raise LookupError("Campaign not found.")

        # Idempotency check
        idempotency_key: Optional[str] = getattr(request, "idempotency_key", None)
        if idempotency_key:
            idempotency_key = hashlib.sha256(f"cp11:{db_campaign.revision}:{idempotency_key}".encode()).hexdigest()
        if idempotency_key:
            existing_run_res = await db.execute(
                select(MatchRun)
                .where(
                    MatchRun.campaign_id == db_campaign.id,
                    MatchRun.idempotency_key == idempotency_key,
                    MatchRun.campaign_revision == db_campaign.revision,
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

        brief_text = campaign_query(db_campaign)
        col = get_chroma_collection()
        total_vectors = col.count()

        match_run = MatchRun(
            id=uuid.uuid4(),
            campaign_id=db_campaign.id,
            owner_id=current_user_id,
            idempotency_key=idempotency_key,
            num_requested=request.num_results,
            matches_found=0,
            campaign_revision=db_campaign.revision,
        )

        if total_vectors == 0:
            db.add(match_run)
            await db.commit()
            return match_run.id, []

        niche_vector, query_vector = await asyncio.gather(
            AIEngine.get_embedding(db_campaign.niche), AIEngine.get_embedding(brief_text),
        )
        selected_platforms = set(db_campaign.platforms or [])
        fetch_k = min(total_vectors, max(request.num_results * 4, 64))
        options = {}
        if selected_platforms and db_campaign.platform_mode == "required":
            options["where"] = {"platform": {"$in": sorted(
                selected_platforms | {p.title() for p in selected_platforms} |
                {"YouTube" for p in selected_platforms if p == "youtube"}
            )}}
        chroma_results = col.query(
            query_embeddings=[niche_vector, query_vector], n_results=fetch_k, include=["distances"], **options
        )

        ids_list = (chroma_results.get("ids") or [[]])[0]
        distances_list = (chroma_results.get("distances") or [[]])[0]
        context_cosines = {
            str(raw_id): 1.0 - float(distance)
            for raw_id, distance in zip(chroma_results["ids"][1], chroma_results["distances"][1])
        }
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
        topical_peak = max((
            1.0 - distance for creator_id, distance in valid_pairs
            if creator_id in influencers_map and (influencers_map[creator_id].bio or influencers_map[creator_id].niche_tags
                                                    or influencers_map[creator_id].recent_posts)
        ), default=0.0)

        strict_budget = bool(getattr(request, "strict_budget", False))
        scored_candidates: List[dict] = []

        for inf_uuid, distance in valid_pairs:
            inf = influencers_map.get(inf_uuid)
            if inf is None:
                # Stale vector reference in ChromaDB (deleted from PostgreSQL)
                continue
            if db_campaign.platform_mode == "required" and inf.platform.lower() not in selected_platforms:
                continue

            topical_cosine = 1.0 - distance
            context_cosine = context_cosines.get(str(inf_uuid), 0.0)
            semantic_floor = max(0.27, topical_peak - 0.08) if context_cosine >= 0.36 else 0.48
            topics = profile_relevance(
                db_campaign.niche, inf.bio, inf.niche_tags, inf.recent_posts, topical_cosine,
                semantic_floor=semantic_floor,
            )
            if topics is None:
                continue
            semantic_score = ScoringEngine.normalize_cosine_distance(1.0 - (topical_cosine + context_cosine) / 2)
            metrics = ScoringEngine.calculate_metrics(
                followers=inf.follower_count,
                following=inf.following_count,
                likes=inf.total_likes,
                comments=inf.total_comments,
                has_engagement_metrics=bool(inf.has_engagement_metrics),
                sample_size=inf.engagement_sample_size,
            )
            auth_score = ScoringEngine.calculate_authenticity(
                er=metrics["er"],
                clr=metrics["clr"],
                ffr=metrics["ffr"],
                platform=inf.platform,
                engagement_available=metrics["engagement_available"],
            )
            known_price = inf.price_per_post if inf.price_currency and (inf.price_per_post or 0) > 0 else None
            comparable_price = known_price if db_campaign.currency == inf.price_currency else None
            budget_fit, budget_score = ScoringEngine.evaluate_budget_fit(comparable_price, db_campaign.budget)
            if strict_budget and budget_fit is not True:
                continue

            reach_fit, reach_score = ScoringEngine.evaluate_reach_fit(
                inf.follower_count, db_campaign.target_reach
            )
            composite_fit = ScoringEngine.calculate_composite_fit(
                semantic_score=semantic_score,
                authenticity_score=auth_score,
                budget_score=budget_score,
                reach_score=reach_score,
            )
            cpe = ScoringEngine.calculate_cpe(
                price_per_post=comparable_price,
                expected_engagements=metrics["expected_engagements"],
            )

            scored_candidates.append(
                {
                    "inf": inf,
                    "topics": topics,
                    "topical_band": round(topical_cosine * 10),
                    "metrics": metrics,
                    "semantic_score": semantic_score,
                    "auth_score": auth_score,
                    "composite_fit": composite_fit,
                    "cpe": cpe,
                    "budget_fit": budget_fit,
                    "reach_fit": reach_fit,
                    "pricing_available": known_price is not None,
                    "engagement_available": metrics["engagement_available"],
                }
            )

        # Deterministic sort: highest composite score, then semantic, then username tie-breaker
        scored_candidates.sort(key=lambda c: (
            -c["topical_band"], -c["composite_fit"],
            db_campaign.platform_mode == "preferred" and c["inf"].platform.lower() not in selected_platforms,
            -c["semantic_score"], c["inf"].platform, c["inf"].username,
        ))
        top_candidates = scored_candidates[: request.num_results]

        # Optional bounded-concurrency LLM rationales
        explanations = await generate_explanations(brief_text, top_candidates) if request.include_explanations else {}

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
                explanation=explanations.get(rank) or _profile_explanation(candidate, db_campaign, selected_platforms),
                explanation_source="gemini" if explanations.get(rank) else "deterministic",
            )
            db.add(db_match)
            final_payload.append(_serialize_match_result(db_match, inf))

        await db.commit()
        return match_run.id, final_payload
