#!/usr/bin/env python3
"""
CP-15V — Controlled Progressive Synthetic Staging Loader (50 -> 100 -> 250 -> 500).

Populates a dedicated staging PostgreSQL + pgvector database with clearly labeled
synthetic creators (`platform_user_id LIKE 'SYNTH_%'`) and real normalized 384-dim
ONNX FP32 embeddings, verifying complete creator-vector coverage and measuring
matching/FTS performance across 5 domains at each stage.

Safety Guards:
  - Refuses ENVIRONMENT=production.
  - Aborts immediately if ANY non-synthetic creator exists in `influencers`.
  - Never imports local private data or generates random Gaussian vectors.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

import app.models.campaign  # noqa: F401
import app.models.user  # noqa: F401
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.campaign import Campaign
from app.models.influencer import CreatorProvenanceRecord, Influencer, VectorSyncOutbox
from app.models.user import User
from app.services.ai import EMBEDDING_NORMALIZATION_VERSION
from app.services.matching import MatchingOrchestrator
from app.services.vector_repository import PgVectorRepository
from app.services.vector_sync import build_semantic_document
from engineering.validation.synthetic_catalogue import (
    DEFAULT_SEED,
    GENERATOR_VERSION,
    SyntheticCreator,
    generate_synthetic_catalogue,
)

DEFAULT_STAGES = (50, 100, 250, 500)
DOMAIN_PROBES = (
    ("technology_gadgets", "wireless headphones and mechanical keyboards", "remote engineers and desk setup buyers", "youtube", "required"),
    ("fashion_lifestyle", "sustainable cotton and handloom outfits", "professionals seeking breathable wardrobe pieces", "instagram", "required"),
    ("food_restaurants", "artisan espresso and specialty sourdough", "city diners exploring local cafes and bakeries", "youtube", "preferred"),
    ("education_coding", "python fundamentals and SQL database design", "beginners learning practical software engineering", "youtube", "required"),
    ("travel_lifestyle", "regional rail itineraries and Himalayan day treks", "slow travelers planning mountain and heritage routes", "instagram", "preferred"),
)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _precompute_onnx_embeddings(creators: list[SyntheticCreator]) -> dict[str, tuple[str, list[float]]]:
    """Compute real normalized 384-dim ONNX FP32 embeddings with deduplicated documents."""
    from app.services.ai import OnnxEmbeddingRuntime

    runtime = OnnxEmbeddingRuntime(
        model_dir=Path(settings.ONNX_MODEL_DIR),
        model_filename=settings.ONNX_MODEL_FILENAME,
        expected_revision=settings.EMBEDDING_MODEL_REVISION,
        verify_checksum=settings.ONNX_VERIFY_CHECKSUM,
        intra_op_threads=settings.ONNX_INTRA_OP_THREADS,
        inter_op_threads=settings.ONNX_INTER_OP_THREADS,
    )
    doc_cache: dict[str, list[float]] = {}
    out: dict[str, tuple[str, list[float]]] = {}
    for c in creators:
        stub = Influencer(
            id=uuid.UUID(c.id),
            username=c.username,
            platform=c.platform,
            bio=c.bio,
            niche_tags=c.niche_tags,
            recent_posts="",
        )
        doc = build_semantic_document(stub)
        vec = doc_cache.get(doc)
        if vec is None:
            vec = runtime.encode_sync(doc)
            doc_cache[doc] = vec
        out[c.id] = (doc, vec)
    return out


async def _guard_synthetic_only(db: AsyncSession) -> None:
    if settings.ENVIRONMENT.strip().lower() == "production" or os.getenv("ENVIRONMENT", "").strip().lower() == "production":
        raise RuntimeError("Refusing to load synthetic fixtures in production environment.")
    non_synth = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Influencer)
                .where(
                    (Influencer.platform_user_id.is_(None))
                    | (~Influencer.platform_user_id.like("SYNTH_%"))
                )
            )
        ).scalar()
        or 0
    )
    if non_synth > 0:
        raise RuntimeError(
            f"Safety abort: found {non_synth} non-synthetic creators in 'influencers'. "
            "Synthetic loader refuses to mix or overwrite real/legacy creator records."
        )


async def _ensure_probe_user(db: AsyncSession) -> User:
    probe_email = "cp15v.synthetic.probe@matchinfluence.staging.invalid"
    existing = (await db.execute(select(User).where(User.email == probe_email))).scalar_one_or_none()
    if existing is not None:
        return existing
    user = User(
        id=uuid.uuid4(),
        email=probe_email,
        hashed_password="!probe-account-no-login",
        full_name="Synthetic Stage Probe",
        is_email_verified=True,
        role="marketer",
    )
    db.add(user)
    await db.flush()
    return user


async def _upsert_stage(
    db: AsyncSession,
    creators: list[SyntheticCreator],
    emb_map: dict[str, tuple[str, list[float]]],
    pg_repo: PgVectorRepository,
) -> None:
    keep_ids = [uuid.UUID(c.id) for c in creators]
    await db.execute(
        delete(Influencer).where(
            Influencer.platform_user_id.like("SYNTH_%"),
            ~Influencer.id.in_(keep_ids),
        )
    )
    await db.flush()

    existing_rows = {
        row.id: row
        for row in (await db.execute(select(Influencer).where(Influencer.id.in_(keep_ids)))).scalars().all()
    }
    existing_prov = {
        row.influencer_id: row
        for row in (
            await db.execute(
                select(CreatorProvenanceRecord).where(
                    CreatorProvenanceRecord.influencer_id.in_(keep_ids),
                    CreatorProvenanceRecord.source_provider == GENERATOR_VERSION,
                )
            )
        )
        .scalars()
        .all()
    }
    existing_outbox = {
        row.influencer_id: row
        for row in (
            await db.execute(select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id.in_(keep_ids)))
        )
        .scalars()
        .all()
    }

    now = datetime.now(timezone.utc)
    for c in creators:
        cid = uuid.UUID(c.id)
        collected_dt = datetime.fromisoformat(c.collected_at)
        likes = 0
        comments = 0
        if c.has_engagement_metrics and c.engagement_rate is not None and c.engagement_sample_size:
            total_inter = int(round((c.engagement_rate / 100.0) * c.follower_count * c.engagement_sample_size))
            likes = int(round(total_inter * 0.92))
            comments = max(0, total_inter - likes)

        inf = existing_rows.get(cid)
        if inf is None:
            inf = Influencer(
                id=cid,
                username=c.username,
                platform=c.platform,
                platform_user_id=c.platform_user_id,
                full_name=c.full_name,
                follower_count=c.follower_count,
                following_count=c.following_count,
                total_likes=likes,
                total_comments=comments,
                engagement_sample_size=c.engagement_sample_size,
                has_engagement_metrics=c.has_engagement_metrics,
                price_per_post=c.price_per_post,
                price_currency=c.price_currency,
                has_pricing=c.has_pricing,
                bio=c.bio,
                niche_tags=c.niche_tags,
                engagement_rate=c.engagement_rate,
                source=c.source,
                scraped_at=collected_dt,
            )
            db.add(inf)
        else:
            inf.username = c.username
            inf.platform = c.platform
            inf.platform_user_id = c.platform_user_id
            inf.full_name = c.full_name
            inf.follower_count = c.follower_count
            inf.following_count = c.following_count
            inf.total_likes = likes
            inf.total_comments = comments
            inf.engagement_sample_size = c.engagement_sample_size
            inf.has_engagement_metrics = c.has_engagement_metrics
            inf.price_per_post = c.price_per_post
            inf.price_currency = c.price_currency
            inf.has_pricing = c.has_pricing
            inf.bio = c.bio
            inf.niche_tags = c.niche_tags
            inf.engagement_rate = c.engagement_rate
            inf.source = c.source
            inf.scraped_at = collected_dt

    await db.flush()

    for c in creators:
        cid = uuid.UUID(c.id)
        collected_dt = datetime.fromisoformat(c.collected_at)
        prov = existing_prov.get(cid)
        if prov is None:
            prov = CreatorProvenanceRecord(
                id=uuid.uuid4(),
                influencer_id=cid,
                source_provider=GENERATOR_VERSION,
                source_type="synthetic_fixture",
                collected_at=collected_dt,
                expires_at=now + timedelta(days=365),
                deletion_policy="synthetic_reset_anytime",
                data_quality_status="partial" if c.is_sparse else "verified",
                allow_public_profile=True,
                allow_engagement_metrics=c.has_engagement_metrics,
                allow_contact_info=False,
                allow_pricing_data=c.has_pricing,
                allow_audience_demographics=False,
                allow_derivative_embeddings=True,
                verified_rate_minor_units=c.verified_rate_minor_units if c.has_pricing else None,
                verified_rate_currency=c.price_currency if c.has_pricing else None,
                rate_verified_at=collected_dt if c.has_pricing else None,
                rate_expires_at=(now + timedelta(days=365)) if c.has_pricing else None,
            )
            db.add(prov)

        ob = existing_outbox.get(cid)
        if ob is None:
            db.add(
                VectorSyncOutbox(
                    id=uuid.uuid4(),
                    influencer_id=cid,
                    status="synced",
                    attempts=1,
                    created_at=now,
                    updated_at=now,
                )
            )

    await db.flush()

    for c in creators:
        cid = uuid.UUID(c.id)
        doc, vec = emb_map[c.id]
        await pg_repo.upsert(
            db=db,
            influencer_id=cid,
            embedding=vec,
            metadata={"platform": c.platform, "source": GENERATOR_VERSION},
            document=doc,
            model_version=settings.EMBEDDING_MODEL_NAME,
            model_revision=settings.EMBEDDING_MODEL_REVISION,
        )

    await db.commit()


class _ProbeMatchReq:
    def __init__(self, campaign_id: uuid.UUID, num_results: int = 10):
        self.campaign_id = campaign_id
        self.num_results = num_results
        self.include_explanations = False
        self.idempotency_key = None
        self.strict_budget = False


async def _measure_stage(db: AsyncSession, size: int, creators: list[SyntheticCreator], pg_repo: PgVectorRepository) -> dict[str, Any]:
    creator_count = int((await db.execute(select(func.count()).select_from(Influencer))).scalar() or 0)
    vector_count = await pg_repo.count(db)
    probe_user = await _ensure_probe_user(db)

    match_latencies: list[float] = []
    fts_latencies: list[float] = []
    compliance_passes = 0
    all_relevance: list[float] = []
    tier_counts = {"High": 0, "Medium": 0, "Low": 0}
    total_returned = 0

    for domain, niche, audience, platform, mode in DOMAIN_PROBES:
        camp = Campaign(
            id=uuid.uuid4(),
            owner_id=probe_user.id,
            niche=niche,
            audience=audience,
            budget=50000.0,
            currency="INR",
            target_reach=25000,
            platforms=[platform],
            platform_mode=mode,
            brief_text=f"Synthetic stage {size} probe for {domain}",
        )
        db.add(camp)
        await db.commit()

        t_m0 = time.perf_counter()
        _run, results = await MatchingOrchestrator.find_best_matches(db, _ProbeMatchReq(camp.id, 10), probe_user.id)
        match_latencies.append((time.perf_counter() - t_m0) * 1000.0)

        t_f0 = time.perf_counter()
        await pg_repo.query_fts(
            db,
            f"{niche} {audience}",
            limit=20,
            required_platforms={platform} if mode == "required" else None,
        )
        fts_latencies.append((time.perf_counter() - t_f0) * 1000.0)

        if mode == "required":
            ok_plat = all(item["platform"].lower() == platform for item in results)
            if ok_plat:
                compliance_passes += 1
        else:
            compliance_passes += 1

        for item in results:
            total_returned += 1
            if item.get("relevance_score") is not None:
                all_relevance.append(float(item["relevance_score"]))
            tier = item.get("data_confidence_tier")
            if tier in tier_counts:
                tier_counts[tier] += 1

        await db.delete(camp)
        await db.commit()

    await db.delete(probe_user)
    await db.commit()

    domain_counts: dict[str, int] = {}
    for c in creators:
        domain_counts[c.domain] = domain_counts.get(c.domain, 0) + 1
    non_ascii_count = sum(1 for c in creators if any(ord(ch) > 127 for ch in c.bio))

    return {
        "stage_size": size,
        "creator_count": creator_count,
        "vector_count": vector_count,
        "vector_coverage_ratio": round(vector_count / creator_count, 4) if creator_count else 0.0,
        "domain_counts": domain_counts,
        "multilingual_creator_count": non_ascii_count,
        "matching_p50_ms": round(statistics.median(match_latencies), 2) if match_latencies else 0.0,
        "matching_p95_ms": _percentile(match_latencies, 95.0),
        "fts_p95_ms": _percentile(fts_latencies, 95.0),
        "required_platform_compliance_rate": round(compliance_passes / len(DOMAIN_PROBES), 4),
        "total_results_across_5_probes": total_returned,
        "avg_relevance_score": round(statistics.mean(all_relevance), 2) if all_relevance else None,
        "confidence_tiers_returned": tier_counts,
        "embedding_backend": settings.EMBEDDING_BACKEND,
        "vector_backend": settings.VECTOR_BACKEND,
        "embedding_normalization": EMBEDDING_NORMALIZATION_VERSION,
    }


async def run_stages(args: argparse.Namespace) -> dict[str, Any]:
    stages = [int(s.strip()) for s in args.stages.split(",") if s.strip()]
    pg_repo = PgVectorRepository()
    all_creators_by_size = {s: generate_synthetic_catalogue(s, seed=args.seed) for s in stages}
    unique_creators: dict[str, SyntheticCreator] = {}
    for s in stages:
        for c in all_creators_by_size[s]:
            unique_creators[c.id] = c

    t_emb0 = time.perf_counter()
    emb_map = _precompute_onnx_embeddings(list(unique_creators.values()))
    emb_ms = round((time.perf_counter() - t_emb0) * 1000.0, 2)

    stage_results: list[dict[str, Any]] = []
    async with AsyncSessionLocal() as db:
        await _guard_synthetic_only(db)
        for s in stages:
            creators = all_creators_by_size[s]
            t_load0 = time.perf_counter()
            await _upsert_stage(db, creators, emb_map, pg_repo)
            load_ms = round((time.perf_counter() - t_load0) * 1000.0, 2)
            metrics = await _measure_stage(db, s, creators, pg_repo)
            metrics["stage_load_ms"] = load_ms
            stage_results.append(metrics)

    # Confirm db_stats size
    async with AsyncSessionLocal() as db:
        size_bytes = int((await db.execute(text("SELECT pg_total_relation_size('influencer_vectors')"))).scalar() or 0)

    return {
        "script": "load_staging_synthetic_catalogue.py",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": args.env_label,
        "generator_version": GENERATOR_VERSION,
        "onnx_precompute_unique_creators": len(unique_creators),
        "onnx_precompute_ms": emb_ms,
        "final_influencer_vectors_mib": round(size_bytes / (1024 * 1024), 4),
        "stages": stage_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-15V Controlled Synthetic Staging Loader (50->500)")
    parser.add_argument("--stages", type=str, default="50,100,250,500", help="Comma-separated synthetic stages")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--env-label", type=str, default="staging", help="Label recorded in output JSON")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    # Enforce pgvector + onnx inside this controlled loader
    settings.VECTOR_BACKEND = "pgvector"
    settings.EMBEDDING_BACKEND = "onnx"

    report = asyncio.run(run_stages(args))
    text_out = json.dumps(report, indent=2)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text_out + "\n", encoding="utf-8")
    print(text_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
