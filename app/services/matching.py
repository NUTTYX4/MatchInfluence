import asyncio
import hashlib
import json
import logging
import uuid
from collections import OrderedDict
from typing import List, Optional, Tuple

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.campaign import Campaign, MatchResult, MatchRun
from app.models.influencer import Influencer
from app.services.ai import AIEngine, EMBEDDING_NORMALIZATION_VERSION
from app.services.llm import generate_explanations
from app.services.relevance import adaptive_profile_relevance, profile_relevance, topic_words
from app.services.scoring import ScoringEngine
from app.services.vector_repository import get_vector_repository

logger = logging.getLogger(__name__)
_CAMPAIGN_CACHE_SIZE = 128
_campaign_embeddings: OrderedDict[tuple, tuple[List[float], List[float]]] = OrderedDict()
_campaign_explanations: OrderedDict[tuple, dict[int, str]] = OrderedDict()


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
    relevance_val = (
        int(round(mr.relevance_score))
        if mr.relevance_score is not None
        else (int(round(mr.semantic_score)) if mr.semantic_score is not None else 0)
    )
    return {
        "rank": mr.rank,
        "influencer_id": str(inf.id),
        "username": inf.username,
        "platform": inf.platform,
        "follower_count": inf.follower_count,
        "engagement_rate": inf.engagement_rate if engagement_known else None,
        "composite_score": int(round(mr.composite_score)),
        "semantic_score": int(round(mr.semantic_score)) if mr.semantic_score is not None else 0,
        "relevance_score": relevance_val,
        "data_confidence": round(mr.data_confidence, 1) if mr.data_confidence is not None else None,
        "data_confidence_tier": mr.data_confidence_tier,
        "data_quality_reasons": list(mr.data_quality_reasons) if mr.data_quality_reasons else [],
        "recommendation_evidence": list(mr.recommendation_evidence) if mr.recommendation_evidence else [],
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
    ) -> Tuple[MatchRun, List[dict]]:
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
                return existing_run, [
                    _serialize_match_result(r, r.influencer)
                    for r in ordered
                    if r.influencer is not None
                ]

        brief_text = campaign_query(db_campaign)
        repo = get_vector_repository()
        algorithm_version = f"{settings.MATCHING_ALGORITHM}:{repo.backend_name}"

        match_run = MatchRun(
            id=uuid.uuid4(),
            campaign_id=db_campaign.id,
            owner_id=current_user_id,
            idempotency_key=idempotency_key,
            ranking_algorithm_version=algorithm_version,
            num_requested=request.num_results,
            matches_found=0,
            campaign_revision=db_campaign.revision,
        )

        embedding_key = (
            current_user_id, db_campaign.id, db_campaign.revision,
            hashlib.sha256(brief_text.encode()).digest(), settings.EMBEDDING_BACKEND,
            settings.EMBEDDING_MODEL_NAME, settings.EMBEDDING_MODEL_REVISION,
            settings.ONNX_MODEL_FILENAME, settings.EMBEDDING_DIM, EMBEDDING_NORMALIZATION_VERSION,
        )
        embeddings = _campaign_embeddings.get(embedding_key)
        fetch_k = max(request.num_results * 4, 64)
        # The SQL LIMIT already handles small catalogues. Check emptiness before loading a cold runtime.
        if repo.backend_name == "chroma" or embeddings is None:
            fetch_k = min(fetch_k, await repo.count(db))
        if fetch_k == 0:
            db.add(match_run)
            await db.commit()
            return match_run, []

        if embeddings is None:
            niche_vector, query_vector = await asyncio.gather(
                AIEngine.get_embedding(db_campaign.niche), AIEngine.get_embedding(brief_text),
            )
            _campaign_embeddings[embedding_key] = (niche_vector, query_vector)
            if len(_campaign_embeddings) > _CAMPAIGN_CACHE_SIZE:
                _campaign_embeddings.popitem(last=False)
        else:
            _campaign_embeddings.move_to_end(embedding_key)
            niche_vector, query_vector = embeddings

        selected_platforms = set(db_campaign.platforms or [])
        req_platforms = selected_platforms if (selected_platforms and db_campaign.platform_mode == "required") else None
        neighbors, context_cosines = await repo.query_dual(
            db=db,
            niche_vector=niche_vector,
            context_vector=query_vector,
            fetch_k=fetch_k,
            required_platforms=req_platforms,
        )

        valid_pairs: List[Tuple[uuid.UUID, float]] = [(n.influencer_id, n.distance) for n in neighbors]
        fts_pre_hits: Optional[List[Tuple[uuid.UUID, float]]] = None
        if settings.MATCHING_ALGORITHM == "fts_dense_rrf":
            q_text_union = f"{db_campaign.niche} {db_campaign.audience}".strip()
            fts_pre_hits = await repo.query_fts(
                db=db,
                query_text=q_text_union,
                limit=fetch_k,
                required_platforms=req_platforms,
            )
            seen_dense = {uid for uid, _ in valid_pairs}
            extra_fts_ids = [uid for uid, _score in fts_pre_hits if uid not in seen_dense]
            if extra_fts_ids:
                extra_embs = await repo.get_embeddings(db, extra_fts_ids)
                for uid in extra_fts_ids:
                    vec = extra_embs.get(str(uid))
                    if not vec or len(vec) != len(niche_vector):
                        continue
                    na = sum(x * x for x in vec) ** 0.5
                    nn = sum(x * x for x in niche_vector) ** 0.5
                    nq = sum(x * x for x in query_vector) ** 0.5
                    if na <= 1e-12 or nn <= 1e-12 or nq <= 1e-12:
                        continue
                    topical_cos = max(-1.0, min(1.0, sum(a * b for a, b in zip(vec, niche_vector)) / (na * nn)))
                    ctx_cos = max(-1.0, min(1.0, sum(a * b for a, b in zip(vec, query_vector)) / (na * nq)))
                    valid_pairs.append((uid, 1.0 - topical_cos))
                    context_cosines[str(uid)] = ctx_cos

        if not valid_pairs:
            db.add(match_run)
            await db.commit()
            return match_run, []

        matched_uuids = [pair[0] for pair in valid_pairs]
        inf_res = await db.execute(select(Influencer).where(Influencer.id.in_(matched_uuids)))
        influencers_map = {inf.id: inf for inf in inf_res.scalars().all()}
        use_adaptive = settings.MATCHING_ALGORITHM in {"adaptive_qualified", "fts_dense_rrf"}
        if use_adaptive:
            niche_terms = topic_words(db_campaign.niche)
            topical_peak = max(
                (
                    1.0 - distance
                    for creator_id, distance in valid_pairs
                    if creator_id in influencers_map
                    and (
                        len(
                            niche_terms
                            & topic_words(
                                " ".join(
                                    [
                                        influencers_map[creator_id].bio or "",
                                        *(influencers_map[creator_id].niche_tags or []),
                                        influencers_map[creator_id].recent_posts or "",
                                    ]
                                )
                            )
                        )
                        >= 2
                        or context_cosines.get(str(creator_id), 0.0) >= 0.32
                    )
                ),
                default=0.0,
            )
        else:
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
            if use_adaptive:
                semantic_floor = max(0.28, topical_peak - 0.09) if context_cosine >= 0.32 else 0.46
                topics = adaptive_profile_relevance(
                    db_campaign.niche, inf.bio, inf.niche_tags, inf.recent_posts,
                    topical_cosine, context_cosine, semantic_floor=semantic_floor,
                )
            else:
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
            data_conf, data_conf_tier, data_quality_reasons = ScoringEngine.evaluate_data_confidence(
                bio=inf.bio,
                niche_tags=inf.niche_tags,
                recent_posts=inf.recent_posts,
                engagement_available=metrics["engagement_available"],
                engagement_sample_size=inf.engagement_sample_size,
                pricing_available=known_price is not None,
                comparable_price=comparable_price is not None,
                follower_count=inf.follower_count,
                platform_user_id=inf.platform_user_id,
                campaign_location=db_campaign.location,
            )
            # Relevance score is purely topical/semantic (never penalized by missing creator rates)
            if settings.MATCHING_ALGORITHM == "adaptive_qualified":
                joint_sim = max(0.0, (topical_cosine + context_cosine) / 2.0)
                relevance_0_1 = min(1.0, joint_sim + (0.03 * min(2, len(topics))))
            else:
                lexical_boost = min(0.08, 0.025 * len(topics)) if settings.MATCHING_ALGORITHM == "dense_lexical_boost" else 0.0
                relevance_0_1 = min(1.0, max(0.0, semantic_score + lexical_boost))
            evidence_items: list[str] = []
            if topics:
                evidence_items.append(f"Matched topical terms: {', '.join(topics)}")
            else:
                evidence_items.append("Qualified via semantic similarity to confirmed campaign niche")
            if inf.platform.lower() in selected_platforms:
                evidence_items.append(f"Platform aligned ({inf.platform})")
            if inf.follower_count > 0:
                evidence_items.append(f"Audience proxy: {inf.follower_count:,} followers/subscribers")

            scored_candidates.append(
                {
                    "inf": inf,
                    "topics": topics,
                    "topical_band": round(topical_cosine * 10),
                    "metrics": metrics,
                    "semantic_score": semantic_score,
                    "relevance_score": round(relevance_0_1 * 100.0, 2),
                    "data_confidence": data_conf,
                    "data_confidence_tier": data_conf_tier,
                    "data_quality_reasons": data_quality_reasons,
                    "recommendation_evidence": evidence_items,
                    "auth_score": auth_score,
                    "composite_fit": composite_fit,
                    "cpe": cpe,
                    "budget_fit": budget_fit,
                    "reach_fit": reach_fit,
                    "pricing_available": known_price is not None,
                    "engagement_available": metrics["engagement_available"],
                }
            )

        # Deterministic sort honoring selected algorithm
        if settings.MATCHING_ALGORITHM == "adaptive_qualified":
            scored_candidates.sort(
                key=lambda c: (
                    db_campaign.platform_mode == "preferred" and c["inf"].platform.lower() not in selected_platforms,
                    -round(c["relevance_score"] / 2.0),
                    -c["composite_fit"],
                    -c["data_confidence"],
                    -c["relevance_score"],
                    c["inf"].platform,
                    c["inf"].username,
                )
            )
        elif settings.MATCHING_ALGORITHM in {"dense_qualified", "dense_lexical_boost"}:
            scored_candidates.sort(
                key=lambda c: (
                    -c["relevance_score"],
                    db_campaign.platform_mode == "preferred" and c["inf"].platform.lower() not in selected_platforms,
                    -c["composite_fit"],
                    c["inf"].platform,
                    c["inf"].username,
                )
            )
        elif settings.MATCHING_ALGORITHM in {"weighted_rrf", "weighted_rrf_mmr", "fts_dense_rrf"}:
            # Independent lexical retrieval: use PostgreSQL tsvector FTS when available,
            # or independent token-overlap ranking across candidates.
            q_text = f"{db_campaign.niche} {db_campaign.audience}".strip()
            fts_hits = (
                fts_pre_hits
                if fts_pre_hits is not None
                else await repo.query_fts(
                    db=db,
                    query_text=q_text,
                    limit=fetch_k,
                    required_platforms=req_platforms,
                )
            )
            fts_rank_by_id: dict[uuid.UUID, int] = {
                uid: rank_idx for rank_idx, (uid, _score) in enumerate(fts_hits, 1)
            }
            q_tokens = topic_words(q_text)
            dense_order = sorted(
                range(len(scored_candidates)),
                key=lambda i: (-scored_candidates[i]["semantic_score"], i),
            )
            if fts_rank_by_id:
                lex_order = sorted(
                    range(len(scored_candidates)),
                    key=lambda i: (
                        fts_rank_by_id.get(scored_candidates[i]["inf"].id, fetch_k + 100),
                        -len(
                            q_tokens
                            & topic_words(
                                " ".join(
                                    [
                                        scored_candidates[i]["inf"].bio or "",
                                        *(scored_candidates[i]["inf"].niche_tags or []),
                                        scored_candidates[i]["inf"].recent_posts or "",
                                    ]
                                )
                            )
                        ),
                        i,
                    ),
                )
            else:
                lex_order = sorted(
                    range(len(scored_candidates)),
                    key=lambda i: (
                        -len(
                            q_tokens
                            & topic_words(
                                " ".join(
                                    [
                                        scored_candidates[i]["inf"].bio or "",
                                        *(scored_candidates[i]["inf"].niche_tags or []),
                                        scored_candidates[i]["inf"].recent_posts or "",
                                    ]
                                )
                            )
                        ),
                        i,
                    ),
                )
            rrf_map: dict[int, float] = {}
            for r, idx in enumerate(dense_order, 1):
                rrf_map[idx] = rrf_map.get(idx, 0.0) + settings.MATCHING_RRF_DENSE_WEIGHT / (60.0 + r)
            for r, idx in enumerate(lex_order, 1):
                rrf_map[idx] = rrf_map.get(idx, 0.0) + settings.MATCHING_RRF_LEXICAL_WEIGHT / (60.0 + r)

            rrf_ranked = [
                scored_candidates[i]
                for i in sorted(
                    range(len(scored_candidates)),
                    key=lambda i: (-rrf_map[i], -scored_candidates[i]["composite_fit"], i),
                )
            ]

            if settings.MATCHING_ALGORITHM == "weighted_rrf_mmr" and len(rrf_ranked) > 1:
                # Real Maximal Marginal Relevance (MMR) diversity selection over embeddings
                cand_ids = [c["inf"].id for c in rrf_ranked]
                emb_map = await repo.get_embeddings(db, cand_ids)
                max_rrf = max(rrf_map.values()) or 1.0
                rel_by_id = {
                    scored_candidates[i]["inf"].id: rrf_map[i] / max_rrf
                    for i in range(len(scored_candidates))
                }

                def _pair_sim(a_cand: dict, b_cand: dict) -> float:
                    va = emb_map.get(str(a_cand["inf"].id))
                    vb = emb_map.get(str(b_cand["inf"].id))
                    if va and vb and len(va) == len(vb):
                        dot = sum(x * y for x, y in zip(va, vb))
                        na = sum(x * x for x in va) ** 0.5
                        nb = sum(y * y for y in vb) ** 0.5
                        if na > 1e-12 and nb > 1e-12:
                            return dot / (na * nb)
                    ta = topic_words(" ".join([a_cand["inf"].bio or "", *(a_cand["inf"].niche_tags or [])]))
                    tb = topic_words(" ".join([b_cand["inf"].bio or "", *(b_cand["inf"].niche_tags or [])]))
                    if not ta or not tb:
                        return 0.0
                    return len(ta & tb) / len(ta | tb)

                mmr_lambda = 0.70
                selected_mmr: List[dict] = []
                remaining = list(rrf_ranked)
                target_n = min(request.num_results, len(remaining))
                while remaining and len(selected_mmr) < target_n:
                    if not selected_mmr:
                        selected_mmr.append(remaining.pop(0))
                        continue
                    best_idx = 0
                    best_score = -1e9
                    for idx_r, cand in enumerate(remaining):
                        rel = rel_by_id.get(cand["inf"].id, 0.0)
                        max_sim = max(_pair_sim(cand, chosen) for chosen in selected_mmr)
                        mmr_score = mmr_lambda * rel - (1.0 - mmr_lambda) * max_sim
                        if mmr_score > best_score:
                            best_score = mmr_score
                            best_idx = idx_r
                    selected_mmr.append(remaining.pop(best_idx))
                scored_candidates = selected_mmr
            else:
                scored_candidates = rrf_ranked
        else:
            scored_candidates.sort(key=lambda c: (
                -c["topical_band"], -c["composite_fit"],
                db_campaign.platform_mode == "preferred" and c["inf"].platform.lower() not in selected_platforms,
                -c["semantic_score"], c["inf"].platform, c["inf"].username,
            ))
        top_candidates = scored_candidates[: request.num_results]

        # Optional bounded-concurrency LLM rationales
        explanations = {}
        if request.include_explanations and settings.LLM_MATCH_EXPLANATIONS_ENABLED and settings.LLM_PROVIDER == "gemini":
            # Include the current ordered candidates and their prompt inputs, so edits to the catalogue
            # cannot attach a cached explanation to a different creator or outdated tags.
            creator_inputs = [
                (str(item["inf"].id), item["inf"].platform, (item["inf"].niche_tags or [])[:8])
                for item in top_candidates[:5]
            ]
            explanation_key = (
                embedding_key, settings.LLM_MODEL_NAME,
                hashlib.sha256(json.dumps(creator_inputs).encode()).digest(),
            )
            if explanation_key in _campaign_explanations:
                _campaign_explanations.move_to_end(explanation_key)
                explanations = _campaign_explanations[explanation_key]
            else:
                explanations = await generate_explanations(brief_text, top_candidates)
                if explanations:
                    _campaign_explanations[explanation_key] = explanations
                    if len(_campaign_explanations) > _CAMPAIGN_CACHE_SIZE:
                        _campaign_explanations.popitem(last=False)

        match_run.matches_found = len(top_candidates)
        db.add(match_run)
        await db.flush()

        final_payload: List[dict] = []
        persisted_results = []
        for idx, candidate in enumerate(top_candidates):
            rank = idx + 1
            inf = candidate["inf"]
            match_values = dict(
                id=uuid.uuid4(),
                match_run_id=match_run.id,
                campaign_id=db_campaign.id,
                influencer_id=inf.id,
                rank=rank,
                semantic_score=round(candidate["semantic_score"] * 100.0, 2),
                authenticity_score=round(candidate["auth_score"] * 100.0, 2),
                composite_score=round(candidate["composite_fit"] * 100.0, 2),
                relevance_score=candidate["relevance_score"],
                data_confidence=candidate["data_confidence"],
                data_confidence_tier=candidate["data_confidence_tier"],
                data_quality_reasons=candidate["data_quality_reasons"],
                recommendation_evidence=candidate["recommendation_evidence"],
                cpe=candidate["cpe"],
                budget_fit=candidate["budget_fit"],
                reach_fit=candidate["reach_fit"],
                pricing_available=candidate["pricing_available"],
                engagement_available=candidate["engagement_available"],
                explanation=explanations.get(rank) or _profile_explanation(candidate, db_campaign, selected_platforms),
                explanation_source="gemini" if explanations.get(rank) else "deterministic",
            )
            persisted_results.append(match_values)
            final_payload.append(_serialize_match_result(MatchResult(**match_values), inf))

        if persisted_results:
            await db.execute(insert(MatchResult).values(persisted_results))
        await db.commit()
        return match_run, final_payload
