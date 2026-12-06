"""
Integration & regression tests for MatchInfluence V2 (CP-14C, CP-14D, CP-11D, CP-12B, CP-13B):
- CP-14C: ONNX artifact checksum verification & runtime abstraction metadata
- CP-11D: Public MatchResultItem V2 fields, historical NULL readability, real RRF vs MMR behavior,
          and hardened shortlist optimizer (duplicates, caps, mandatory platforms, irregular budgets)
- CP-12B: Fail-closed authorized source registry, persistent atomic Postgres quotas,
          idempotent batch import with fixture adapters, and TTL expiration propagation
- CP-13B: Conflict-safe shortlist upsert, explicit note clearing, pagination, revision-scoped
          comparison (current/outdated/unavailable), strict verified rate card gate, and feedback alignment
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.campaign import Campaign, MatchResult, MatchRun
from app.models.influencer import CreatorProvenanceRecord, Influencer
from app.services.ai import OnnxEmbeddingRuntime, get_embedding_runtime_info, set_embedding_override
from app.services.ingestion_v2 import (
    ComplianceBlockedError,
    FirstPartyCreatorPortalAdapter,
    InstagramGraphApiFixtureAdapter,
    PersistedIngestionPipeline,
    PersistentQuotaService,
    QuotaExhaustedError,
    YouTubeDataApiV3FixtureAdapter,
    get_authorized_provider_policy,
)
from app.services.shortlist_optimizer import (
    MAX_OPTIMIZER_CREATORS,
    MAX_SUBSET_SIZE,
    ShortlistCandidate,
    optimize_shortlist_dp,
)
from app.services.vector_sync import enqueue_vector_outbox, sync_influencer_vector


async def _register_and_login(client: AsyncClient, email: str, password: str = "StrongPass!2026") -> dict[str, str]:
    reg = await client.post("/auth/register", json={"email": email, "password": password, "full_name": "V2 Integrator"})
    assert reg.status_code in (200, 201), reg.text
    login = await client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    csrf = client.cookies.get("csrf_token")
    assert csrf
    return {"X-CSRF-Token": csrf}


# ---------------------------------------------------------------------------
# CP-14C: ONNX Runtime Checksum & Config Verification
# ---------------------------------------------------------------------------

def test_cp14c_onnx_runtime_rejects_missing_or_tampered_artifacts(tmp_path: Path):
    info = get_embedding_runtime_info()
    assert info["embedding_dim"] == 384
    assert info["model_revision"] == "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"

    # Missing model file fails fast (never triggers runtime download)
    with pytest.raises((FileNotFoundError, ImportError)):
        OnnxEmbeddingRuntime(
            model_dir=tmp_path,
            model_filename="model_fp32.onnx",
            expected_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
            verify_checksum=True,
        )

    # Tampered SHA-256 fails loudly if onnxruntime is installed
    (tmp_path / "model_fp32.onnx").write_bytes(b"corrupted-onnx-bytes")
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "pinned_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                "sha256": {"model_fp32.onnx": "0" * 64, "tokenizer.json": "0" * 64},
            }
        ),
        encoding="utf-8",
    )
    try:
        import onnxruntime  # noqa: F401
        has_ort = True
    except ImportError:
        has_ort = False
    if has_ort:
        with pytest.raises(ValueError, match="Checksum verification failed"):
            OnnxEmbeddingRuntime(
                model_dir=tmp_path,
                model_filename="model_fp32.onnx",
                expected_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                verify_checksum=True,
            )


# ---------------------------------------------------------------------------
# CP-11D: Optimizer Bounds, Duplicate IDs, Mandatory Platforms & Irregular Budgets
# ---------------------------------------------------------------------------

def test_cp11d_shortlist_optimizer_hardening():
    # Rejects duplicate creator_id
    dup_cands = [
        ShortlistCandidate("dup1", "youtube", 800, 1000, "INR"),
        ShortlistCandidate("dup1", "instagram", 700, 1000, "INR"),
    ]
    with pytest.raises(ValueError, match="Duplicate creator_id"):
        optimize_shortlist_dp(dup_cands, budget_minor=5000, currency="INR")

    # Enforces MAX_SUBSET_SIZE and MAX_OPTIMIZER_CREATORS
    with pytest.raises(ValueError, match="MAX_SUBSET_SIZE"):
        optimize_shortlist_dp(
            [ShortlistCandidate("c1", "youtube", 500, 1000, "INR")],
            budget_minor=5000,
            currency="INR",
            max_creators=MAX_SUBSET_SIZE + 1,
        )
    too_many = [ShortlistCandidate(f"c{i}", "youtube", 500, 1000, "INR") for i in range(MAX_OPTIMIZER_CREATORS + 1)]
    with pytest.raises(ValueError, match="MAX_OPTIMIZER_CREATORS"):
        optimize_shortlist_dp(too_many, budget_minor=5000, currency="INR")

    # Clarifies allowed_platforms vs mandatory_platforms coverage
    mixed = [
        ShortlistCandidate("yt1", "youtube", 950, 5000, "INR"),
        ShortlistCandidate("yt2", "youtube", 900, 5000, "INR"),
        ShortlistCandidate("ig1", "instagram", 700, 5000, "INR"),
    ]
    # Without mandatory coverage -> picks yt1 + yt2 (score 1850)
    res_allowed = optimize_shortlist_dp(
        mixed,
        budget_minor=10000,
        currency="INR",
        max_creators=2,
        allowed_platforms={"youtube", "instagram"},
    )
    assert set(res_allowed.selected_ids) == {"yt1", "yt2"}

    # With mandatory_platforms={"youtube", "instagram"} -> MUST cover both platforms (yt1 + ig1, score 1650)
    res_mandatory = optimize_shortlist_dp(
        mixed,
        budget_minor=10000,
        currency="INR",
        max_creators=2,
        allowed_platforms={"youtube", "instagram"},
        mandatory_platforms={"youtube", "instagram"},
    )
    assert set(res_mandatory.selected_ids) == {"yt1", "ig1"}

    # Irregular prime-number costs & large budget state space -> uses bounded BnB without OOM/hang
    irregular = [
        ShortlistCandidate(f"irr_{i}", "youtube", 400 + i * 37, 100003 + i * 7919, "INR")
        for i in range(12)
    ]
    res_irr = optimize_shortlist_dp(irregular, budget_minor=350011, currency="INR", max_creators=3)
    assert res_irr.total_cost_minor <= 350011
    assert res_irr.method in ("exact_bnb", "bounded_bnb")
    assert len(res_irr.selected_ids) >= 1


# ---------------------------------------------------------------------------
# CP-11D: Public Match API V2 Fields, Historical NULL Readability & MMR vs RRF
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cp11d_match_api_exposes_v2_fields_historical_nulls_and_mmr_diversity(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch,
):
    # Deterministic directional embeddings:
    # c1 and c2 are near-identical (cosine ~1.0); c3 is relevant but distinct in secondary dimensions
    vec_q = [1.0, 0.0, 0.0] + [0.0] * 381
    vec_c1 = [0.95, 0.31225, 0.0] + [0.0] * 381
    vec_c2 = [0.949, 0.31527, 0.0] + [0.0] * 381  # Almost identical to c1!
    vec_c3 = [0.88, -0.47497, 0.0] + [0.0] * 381  # Distinct angle from c1 & c2!
    embedding_calls = []

    async def _emb(text_input: str):
        embedding_calls.append(text_input)
        low = text_input.lower()
        if "dup_one" in low:
            return vec_c1
        if "dup_two" in low:
            return vec_c2
        if "diverse_three" in low:
            return vec_c3
        return vec_q

    set_embedding_override(_emb)

    c1 = Influencer(
        id=uuid.uuid4(),
        username="dup_one",
        platform="youtube",
        platform_user_id="UC_D1",
        bio="dup_one skincare dermatologist serum review Bengaluru",
        niche_tags=["skincare", "serum"],
        follower_count=100000,
        engagement_rate=4.2,
        engagement_sample_size=10,
        has_engagement_metrics=True,
    )
    c2 = Influencer(
        id=uuid.uuid4(),
        username="dup_two",
        platform="youtube",
        platform_user_id="UC_D2",
        bio="dup_two skincare dermatologist serum review Bengaluru",
        niche_tags=["skincare", "serum"],
        follower_count=95000,
        engagement_rate=4.1,
        engagement_sample_size=10,
        has_engagement_metrics=True,
    )
    c3 = Influencer(
        id=uuid.uuid4(),
        username="diverse_three",
        platform="youtube",
        platform_user_id="UC_D3",
        bio="diverse_three skincare dermatologist serum clinical formulation guide",
        niche_tags=["skincare", "clinical"],
        follower_count=90000,
        engagement_rate=4.0,
        engagement_sample_size=10,
        has_engagement_metrics=True,
    )
    db_session.add_all([c1, c2, c3])
    await db_session.commit()
    for c in (c1, c2, c3):
        await enqueue_vector_outbox(db_session, c.id)
        await db_session.commit()
        assert await sync_influencer_vector(db_session, c)

    csrf = await _register_and_login(client, "cp11d_user@example.com")
    camp_res = await client.post(
        "/campaigns",
        headers=csrf,
        json={
            "niche": "Skincare serum",
            "audience": "Dermatologist skincare enthusiasts",
            "budget": 100000,
            "currency": "INR",
            "target_reach": 50000,
            "platforms": ["youtube"],
            "platform_mode": "required",
        },
    )
    assert camp_res.status_code == 201, camp_res.text
    camp_id = camp_res.json()["id"]
    embedding_calls.clear()

    # 1. Default cp11_default exposes all V2 fields in public MatchRunResponse
    m_res = await client.post(
        "/match",
        headers=csrf,
        json={"campaign_id": camp_id, "num_results": 3, "include_explanations": False},
    )
    assert m_res.status_code == 200, m_res.text
    body = m_res.json()
    assert body["ranking_algorithm_version"].startswith("cp11_default")
    assert len(body["results"]) == 3
    first = body["results"][0]
    assert first["relevance_score"] is not None
    assert first["data_confidence"] is not None
    assert first["data_confidence_tier"] in ("High", "Medium", "Low")
    assert isinstance(first["data_quality_reasons"], list)
    assert isinstance(first["recommendation_evidence"], list) and len(first["recommendation_evidence"]) >= 1
    assert first["explanation_source"] == "deterministic"
    assert len(embedding_calls) == 2

    # 2. weighted_rrf vs weighted_rrf_mmr produce distinct ranking when c1 & c2 are near-duplicates
    monkeypatch.setattr(settings, "MATCHING_ALGORITHM", "weighted_rrf")
    rrf_res = await client.post(
        "/match",
        headers=csrf,
        json={"campaign_id": camp_id, "num_results": 2, "include_explanations": False},
    )
    assert rrf_res.status_code == 200
    rrf_ids = [r["username"] for r in rrf_res.json()["results"]]
    assert rrf_ids == ["dup_one", "dup_two"]

    monkeypatch.setattr(settings, "MATCHING_ALGORITHM", "weighted_rrf_mmr")
    mmr_res = await client.post(
        "/match",
        headers=csrf,
        json={"campaign_id": camp_id, "num_results": 2, "include_explanations": False},
    )
    assert mmr_res.status_code == 200
    mmr_ids = [r["username"] for r in mmr_res.json()["results"]]
    assert mmr_ids == ["dup_one", "diverse_three"]
    assert len(embedding_calls) == 2

    # 3. Historical MatchResult with NULL V2 fields remains cleanly readable via /analytics
    legacy_run = MatchRun(
        id=uuid.uuid4(),
        campaign_id=uuid.UUID(camp_id),
        owner_id=(await db_session.execute(select(Campaign.owner_id).where(Campaign.id == uuid.UUID(camp_id)))).scalar_one(),
        ranking_algorithm_version=None,
        num_requested=1,
        matches_found=1,
        campaign_revision=1,
    )
    db_session.add(legacy_run)
    await db_session.flush()
    db_session.add(
        MatchResult(
            id=uuid.uuid4(),
            match_run_id=legacy_run.id,
            campaign_id=uuid.UUID(camp_id),
            influencer_id=c1.id,
            rank=1,
            semantic_score=80.0,
            authenticity_score=75.0,
            composite_score=78.0,
            relevance_score=None,
            data_confidence=None,
            data_confidence_tier=None,
            data_quality_reasons=None,
            recommendation_evidence=None,
            pricing_available=False,
            engagement_available=True,
        )
    )
    await db_session.commit()

    an_res = await client.get(f"/campaigns/{camp_id}/analytics")
    assert an_res.status_code == 200, an_res.text
    an_body = an_res.json()
    assert "data_coverage_summary" in an_body
    assert an_body["history_logs"][0]["data_quality_reasons"] == []
    assert an_body["history_logs"][0]["recommendation_evidence"] == []


# ---------------------------------------------------------------------------
# CP-12B: Fail-Closed Registry, Persistent Atomic Quotas & Persisted Pipeline
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cp12b_fail_closed_registry_persistent_quotas_and_batch_pipeline(
    client: AsyncClient,
    db_session: AsyncSession,
):
    # Unknown provider rejected fail-closed (not merely a blocklist!)
    with pytest.raises(ComplianceBlockedError):
        get_authorized_provider_policy("random_unlisted_vendor_xyz")

    # Persistent atomic PostgreSQL quota enforcement
    used1, lim1 = await PersistentQuotaService.reserve_units(
        db_session, "youtube_data_api_v3", 6, daily_limit=10
    )
    assert (used1, lim1) == (6, 10)
    used2, _ = await PersistentQuotaService.reserve_units(
        db_session, "youtube_data_api_v3", 4, daily_limit=10
    )
    assert used2 == 10
    with pytest.raises(QuotaExhaustedError):
        await PersistentQuotaService.reserve_units(
            db_session, "youtube_data_api_v3", 1, daily_limit=10
        )

    # Mocked fixture adapters + idempotent persisted batch import
    now = datetime.now(timezone.utc)
    yt_rec = YouTubeDataApiV3FixtureAdapter.normalize(
        {
            "id": "UC_PIPE_001",
            "snippet": {
                "title": "ಬೆಂಗಳೂರು ಕಾಫಿ ಲ್ಯಾಬ್",
                "customUrl": "@blr_coffee_lab",
                "description": "Specialty pour-over coffee brewing and single-origin espresso tests.",
            },
            "statistics": {"subscriberCount": "45000"},
            "topicCategory": "Coffee",
            "recent_videos": [
                {"viewCount": 12000, "likeCount": 800, "commentCount": 55},
                {"viewCount": 15000, "likeCount": 1020, "commentCount": 80},
            ],
        },
        collected_at=now,
    )
    ig_rec = InstagramGraphApiFixtureAdapter.normalize(
        {
            "id": "IG_PRO_001",
            "username": "mumbai_skincare_pro",
            "name": "Mumbai Skincare Pro",
            "biography": "Evidence-based sunscreen and barrier care.",
            "followers_count": 32000,
            "category": "Skincare",
            "media": [{"like_count": 1100, "comments_count": 48}],
        },
        consent_reference="oauth-consent-ig-001",
        collected_at=now,
    )
    fp_rec = FirstPartyCreatorPortalAdapter.normalize(
        {
            "platform": "youtube",
            "platform_user_id": "UC_FP_001",
            "handle": "@creator_portal_one",
            "display_name": "Creator Portal One",
            "bio": "Self-onboarded tech reviewer with verified rate card.",
            "category": "Tech",
            "followers": 60000,
            "engagement_rate": 4.9,
            "verified_rate_minor_units": 2500000,
            "rate_currency": "INR",
            "consent_reference": "portal-tos-2026-001",
        },
        collected_at=now,
    )

    pipeline = PersistedIngestionPipeline()
    # Unauthorized provider batch is blocked fail-closed
    blocked = await pipeline.import_batch(
        db_session,
        provider_name="mystery_scraper_v9",
        records=[yt_rec],
        sync_vectors=False,
    )
    assert blocked.status.value == "blocked_compliance"
    assert blocked.records_accepted == 0

    # Authorized batches succeed idempotently (running twice updates without duplicating)
    res_ig1 = await pipeline.import_batch(
        db_session,
        provider_name="instagram_graph_api",
        records=[ig_rec, ig_rec],  # includes duplicate!
        quota_units_per_record=1,
        daily_quota_limit=50,
        sync_vectors=True,
    )
    assert res_ig1.status.value == "completed"
    assert res_ig1.records_accepted == 1
    assert res_ig1.records_deduplicated == 1

    res_fp = await pipeline.import_batch(
        db_session,
        provider_name="first_party_creator_portal",
        records=[fp_rec],
        quota_units_per_record=1,
        daily_quota_limit=50,
        sync_vectors=True,
    )
    assert res_fp.status.value == "completed"
    assert res_fp.records_accepted == 1

    # Verify expiration propagation cleans up expired provenance + vectors
    purge_stats = await PersistedIngestionPipeline.propagate_expired_deletions(
        db_session,
        now=now + timedelta(days=45),  # IG 30-day TTL expired; FP 180-day TTL still active!
    )
    assert purge_stats["expired_provenance_removed"] == 1
    assert purge_stats["vectors_deleted"] == 1


# ---------------------------------------------------------------------------
# CP-13B: Atomic Upsert, Explicit Note Clearing, Revision-Scoped Compare & Rate Gate
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cp13b_shortlist_note_clear_revision_compare_and_verified_rate_gate(
    client: AsyncClient,
    db_session: AsyncSession,
):
    now = datetime.now(timezone.utc)
    # inf_1 has has_pricing=True on legacy column ONLY (NO verified CreatorProvenanceRecord!) -> must NOT unlock optimizer
    inf_1 = Influencer(
        id=uuid.uuid4(),
        username="legacy_priced_only",
        platform="youtube",
        platform_user_id="UC_LP1",
        bio="Tech reviews and laptop benchmarks",
        niche_tags=["tech"],
        follower_count=70000,
        engagement_rate=3.5,
        engagement_sample_size=10,
        has_engagement_metrics=True,
        price_per_post=20000.0,
        price_currency="INR",
        has_pricing=True,
    )
    inf_2 = Influencer(
        id=uuid.uuid4(),
        username="verified_rate_creator",
        platform="youtube",
        platform_user_id="UC_VR2",
        bio="Audio gear and headphone reviews",
        niche_tags=["tech"],
        follower_count=55000,
        engagement_rate=4.1,
        engagement_sample_size=10,
        has_engagement_metrics=True,
        price_per_post=18000.0,
        price_currency="INR",
        has_pricing=True,
    )
    db_session.add_all([inf_1, inf_2])
    await db_session.flush()
    # Only inf_2 has a verified current rate card in CreatorProvenanceRecord
    db_session.add(
        CreatorProvenanceRecord(
            id=uuid.uuid4(),
            influencer_id=inf_2.id,
            source_provider="first_party_creator_portal",
            source_type="first_party_opt_in",
            collected_at=now,
            expires_at=now + timedelta(days=90),
            allow_pricing_data=True,
            verified_rate_minor_units=1800000,
            verified_rate_currency="INR",
            rate_verified_at=now,
            rate_expires_at=now + timedelta(days=90),
        )
    )
    await db_session.commit()

    csrf = await _register_and_login(client, "cp13b_user@example.com")
    camp_res = await client.post(
        "/campaigns",
        headers=csrf,
        json={
            "niche": "Tech reviews",
            "audience": "Remote engineers",
            "budget": 100000,
            "currency": "INR",
            "target_reach": 40000,
            "platforms": ["youtube"],
            "platform_mode": "required",
        },
    )
    assert camp_res.status_code == 201
    camp_id = camp_res.json()["id"]

    # 1. Conflict-safe duplicate POST updates atomically without error
    r1 = await client.post(
        f"/campaigns/{camp_id}/shortlist",
        headers=csrf,
        json={"influencer_id": str(inf_1.id), "status": "shortlisted", "notes": "Initial note"},
    )
    assert r1.status_code == 201
    item_id = r1.json()["id"]

    r2 = await client.post(
        f"/campaigns/{camp_id}/shortlist",
        headers=csrf,
        json={"influencer_id": str(inf_1.id), "status": "reviewing"},
    )
    assert r2.status_code == 201
    assert r2.json()["id"] == item_id
    assert r2.json()["status"] == "reviewing"
    assert r2.json()["notes"] == "Initial note"  # Preserved when `notes` omitted

    # 2. Explicit note clearing via `notes: null`
    cleared = await client.patch(
        f"/campaigns/{camp_id}/shortlist/{item_id}",
        headers=csrf,
        json={"notes": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["notes"] is None

    # 3. Compare with only 1 verified rate card (even though both have has_pricing=True!) -> optimizer MUST stay disabled
    cmp1 = await client.get(
        f"/campaigns/{camp_id}/compare",
        params=[("influencer_ids", str(inf_1.id)), ("influencer_ids", str(inf_2.id))],
    )
    assert cmp1.status_code == 200, cmp1.text
    c_body = cmp1.json()
    assert c_body["budget_optimizer_available"] is False
    assert c_body["creators"][0]["verified_rate_available"] is False
    assert c_body["creators"][1]["verified_rate_available"] is True
    assert c_body["creators"][0]["score_status"] == "unavailable"

    # 4. Feedback rejects creator not in specified match_run_id with 400
    run_row = MatchRun(
        id=uuid.uuid4(),
        campaign_id=uuid.UUID(camp_id),
        owner_id=(await db_session.execute(select(Campaign.owner_id).where(Campaign.id == uuid.UUID(camp_id)))).scalar_one(),
        num_requested=1,
        matches_found=1,
        campaign_revision=1,
    )
    db_session.add(run_row)
    await db_session.flush()
    db_session.add(
        MatchResult(
            id=uuid.uuid4(),
            match_run_id=run_row.id,
            campaign_id=uuid.UUID(camp_id),
            influencer_id=inf_1.id,
            rank=1,
            semantic_score=85.0,
            composite_score=82.0,
            relevance_score=85.0,
            data_confidence=70.0,
            data_confidence_tier="Medium",
            pricing_available=False,
            engagement_available=True,
        )
    )
    await db_session.commit()

    bad_fb = await client.post(
        f"/campaigns/{camp_id}/feedback",
        headers=csrf,
        json={
            "influencer_id": str(inf_2.id),  # NOT in run_row!
            "match_run_id": str(run_row.id),
            "verdict": "relevant",
        },
    )
    assert bad_fb.status_code == 400

    # 5. Editing campaign bumps revision -> comparison MUST mark scores as `outdated`, NOT display stale scores!
    edit_res = await client.put(
        f"/campaigns/{camp_id}",
        headers=csrf,
        json={
            "niche": "Tech & Audio reviews",
            "audience": "Remote engineers",
            "budget": 120000,
            "currency": "INR",
            "target_reach": 45000,
            "platforms": ["youtube"],
            "platform_mode": "required",
            "confirmed": True,
        },
    )
    assert edit_res.status_code == 200
    cmp_outdated = await client.get(
        f"/campaigns/{camp_id}/compare",
        params=[("influencer_ids", str(inf_1.id)), ("influencer_ids", str(inf_2.id))],
    )
    assert cmp_outdated.status_code == 200
    assert cmp_outdated.json()["campaign_revision"] == 2
    assert cmp_outdated.json()["creators"][0]["score_status"] == "outdated"
    assert cmp_outdated.json()["creators"][0]["relevance_score"] is None


# ---------------------------------------------------------------------------
# Render + Supabase Compatibility Unit Tests
# ---------------------------------------------------------------------------

def test_supabase_asyncpg_connect_args_and_render_https_email_validation():
    import ssl

    from app.config import Settings
    from app.database import _build_connect_args

    cargs = _build_connect_args(
        "postgresql+asyncpg://mi_runtime_user:pass@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
        "require",
        search_path="public,extensions",
        statement_cache_size=0,
    )
    assert "ssl" in cargs
    assert cargs["ssl"].check_hostname
    assert cargs["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert cargs["statement_cache_size"] == 0
    assert cargs["server_settings"] == {"search_path": "public,extensions"}

    # Render Free blocks SMTP ports 25/465/587 -> EMAIL_TRANSPORT=https_api must pass production validation
    s = Settings(
        ENVIRONMENT="staging",
        JWT_SECRET_KEY="a" * 40,
        DATABASE_URL="postgresql+asyncpg://u:p@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
        SQL_ECHO=False,
        COOKIE_SECURE=True,
        CSRF_ENABLED=True,
        RATE_LIMIT_ENABLED=True,
        REQUIRE_EMAIL_VERIFICATION=True,
        EMAIL_TRANSPORT="https_api",
        EMAIL_API_URL="https://api.resend.com/emails",
        EMAIL_API_KEY="re_synthetic_key_123456",
        SMTP_FROM_EMAIL="no-reply@matchinfluence.app",
        FRONTEND_URL="https://matchinfluence-staging.onrender.com",
        ALLOWED_ORIGINS="https://matchinfluence-staging.onrender.com",
        DATABASE_SSL_MODE="verify-full",
        VECTOR_BACKEND="pgvector",
        EMBEDDING_BACKEND="onnx",
        STAGING_ACCESS_TOKEN="a" * 43,
        RECAPTCHA_ENABLED=True,
        RECAPTCHA_SITE_KEY="synthetic-site-key",
        RECAPTCHA_SECRET_KEY="synthetic-secret-key",
    )
    s.validate_production_startup()  # Must not raise
    for unsafe in (
        {"STAGING_ACCESS_TOKEN": ""},
        {"TRUST_ALL_PROXIES": True},
        {"RECAPTCHA_ENABLED": False, "ALLOW_RECAPTCHA_DISABLED_IN_PROD": True},
        {"DATABASE_SSL_MODE": "verify-ca"},
        {"DATABASE_URL": s.DATABASE_URL.replace(":5432", ":6543")},
        {"EMBEDDING_BACKEND": "torch"},
        {"MIGRATION_DATABASE_URL": s.DATABASE_URL},
    ):
        with pytest.raises(RuntimeError):
            s.model_copy(update=unsafe).validate_production_startup()


@pytest.mark.asyncio
async def test_private_staging_gate_keeps_application_authentication(client, monkeypatch):
    from base64 import b64encode

    from app.config import settings

    token = "a" * 43
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "STAGING_ACCESS_TOKEN", token, raising=False)
    assert (await client.get("/health/live")).status_code == 200
    blocked = await client.get("/auth/config")
    assert blocked.status_code == 401
    assert blocked.headers["www-authenticate"].startswith("Basic ")
    allowed = {"Authorization": "Basic " + b64encode(f"staging:{token}".encode()).decode()}
    assert (await client.get("/auth/config", headers=allowed)).status_code == 200
    assert (await client.get("/auth/me", headers=allowed)).status_code == 401
