from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import Influencer, IngestionJob
from app.services.ai import AIEngine
from app.services.batch_ingestion import run_bounded_ingestion_batch
from app.services.data_service import DataIngestionService
from app.services.scoring import ScoringEngine


def _csrf_headers(client: AsyncClient) -> dict:
    return {"X-CSRF-Token": client.cookies.get("csrf_token", "")}


def _unit_vec(v0: float = 1.0) -> list[float]:
    vec = [0.0] * 384
    vec[0] = v0
    vec[1] = 0.5
    norm = sum(x * x for x in vec) ** 0.5
    return [x / norm for x in vec]


def test_scoring_mathematics_budget_reach_and_missing_data():
    # Missing pricing is NEVER treated as free (cpe=None, budget_fit=None)
    bf, bs = ScoringEngine.evaluate_budget_fit(None, 5000.0)
    assert bf is None
    assert bs == 0.5
    assert ScoringEngine.calculate_cpe(None, 4000) is None

    # Over-budget penalized; within-budget full score
    assert ScoringEngine.evaluate_budget_fit(4000.0, 5000.0) == (True, 1.0)
    over_fit, over_score = ScoringEngine.evaluate_budget_fit(7500.0, 5000.0)
    assert over_fit is False
    assert over_score < 1.0

    # Missing YouTube engagement metrics NOT crushed as 0% bot
    yt_metrics = ScoringEngine.calculate_metrics(100000, 10, 0, 0, has_engagement_metrics=False)
    assert yt_metrics["er"] is None
    assert yt_metrics["engagement_available"] is False
    yt_auth = ScoringEngine.calculate_authenticity(
        yt_metrics["er"], yt_metrics["clr"], yt_metrics["ffr"], "youtube", engagement_available=False
    )
    assert yt_auth >= 0.5

    # Cosine distance bounds
    assert ScoringEngine.normalize_cosine_distance(0.0) == 1.0
    assert ScoringEngine.normalize_cosine_distance(2.0) == 0.0
    assert ScoringEngine.normalize_cosine_distance(99.0) == 0.0


@pytest.mark.asyncio
async def test_matching_empty_db_idempotency_analytics_dedup_and_llm_resilience(
    client: AsyncClient, db_session: AsyncSession
):
    # Health probes
    live = await client.get("/health/live")
    assert live.status_code == 200
    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["dependencies"]["postgres"] == "ok"

    # Register & login
    await client.post("/auth/register", json={"email": "match@example.com", "password": "StrongPassword123"})
    await client.post("/auth/login", json={"email": "match@example.com", "password": "StrongPassword123"})

    camp = await client.post(
        "/campaigns",
        json={"niche": "Tech Reviews", "audience": "Developers", "budget": 2000, "currency": "USD", "target_reach": 50000},
        headers=_csrf_headers(client),
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]

    # Empty DB returns 0 matches cleanly
    empty_match = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5},
        headers=_csrf_headers(client),
    )
    assert empty_match.status_code == 200
    assert empty_match.json()["matches_found"] == 0
    topic_vector = await AIEngine.get_embedding("Tech Reviews")

    # Seed two creators: one within budget with pricing, one without pricing
    await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "affordable_dev",
            "platform": "instagram",
            "follower_count": 80000,
            "following_count": 200,
            "total_likes": 3200,
            "total_comments": 200,
            "engagement_sample_size": 2,
            "has_engagement_metrics": True,
            "price_per_post": 1500.0,
            "price_currency": "USD",
            "bio": "Tech Reviews for Developers",
            "niche_tags": ["tech", "dev"],
            "source": "test",
        },
        topic_vector,
    )
    await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "noprice_yt",
            "platform": "youtube",
            "follower_count": 120000,
            "following_count": 10,
            "has_engagement_metrics": False,
            "price_per_post": None,
            "bio": "YouTube Tech Reviews",
            "niche_tags": ["tech"],
            "source": "test",
        },
        topic_vector,
    )
    await DataIngestionService.save_influencer(
        db_session,
        {"username": "unknown_popular", "platform": "instagram", "follower_count": 10_000_000},
        topic_vector,
    )

    # Idempotent match run (even when LLM is unavailable/malformed)
    m1 = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5, "idempotency_key": "run-key-1"},
        headers=_csrf_headers(client),
    )
    assert m1.status_code == 200
    assert m1.json()["matches_found"] == 2
    by_user = {r["username"]: r for r in m1.json()["results"]}
    assert by_user["affordable_dev"]["budget_fit"] is True
    assert by_user["affordable_dev"]["cpe"] == 0.8824
    assert by_user["affordable_dev"]["explanation_source"] == "deterministic"
    assert "tech" in by_user["affordable_dev"]["explanation"]
    assert by_user["noprice_yt"]["pricing_available"] is False
    assert by_user["noprice_yt"]["cpe"] is None
    assert by_user["noprice_yt"]["engagement_available"] is False

    strict = await client.post("/match", headers=_csrf_headers(client), json={
        "campaign_id": camp_id, "strict_budget": True,
    })
    assert strict.status_code == 200
    assert [row["username"] for row in strict.json()["results"]] == ["affordable_dev"]

    required = await client.post("/campaigns", headers=_csrf_headers(client), json={
        "niche": "Tech Reviews", "audience": "Developers", "budget": 2000,
        "target_reach": 50000, "currency": "INR", "platform_mode": "required", "platforms": ["instagram"],
    })
    assert required.status_code == 201
    filtered = await client.post("/match", headers=_csrf_headers(client), json={"campaign_id": required.json()["id"]})
    assert filtered.status_code == 200
    [priced] = filtered.json()["results"]
    assert priced["platform"] == "instagram" and priced["price_currency"] == "USD"
    assert priced["budget_fit"] is None and priced["cpe"] is None

    # Same idempotency_key returns exact same match_run_id
    m1_dup = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5, "idempotency_key": "run-key-1"},
        headers=_csrf_headers(client),
    )
    assert m1_dup.status_code == 200
    assert m1_dup.json()["match_run_id"] == m1.json()["match_run_id"]

    # Second distinct match run -> analytics aggregates ONLY the latest run (no duplicate inflation)
    m2 = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5},
        headers=_csrf_headers(client),
    )
    assert m2.status_code == 200
    assert m2.json()["match_run_id"] != m1.json()["match_run_id"]

    analytics = await client.get(f"/campaigns/{camp_id}/analytics")
    assert analytics.status_code == 200
    assert analytics.json()["latest_match_run_id"] == m2.json()["match_run_id"]
    assert len(analytics.json()["fit_authenticity_map"]) == 2
    assert len(analytics.json()["cpe_ranking"]) == 2

    # /campaigns/generate rejects incomplete AI extraction without confirmation (422)
    gen = await client.post(
        "/campaigns/generate",
        json={"prompt": "Find me tech creators"},
        headers=_csrf_headers(client),
    )
    assert gen.status_code == 422


@pytest.mark.asyncio
async def test_bounded_background_ingestion_disabled_by_default_and_caps(client, db_session: AsyncSession):
    # Disabled by default
    settings.ENABLE_BACKGROUND_INGESTION = False
    skipped = await run_bounded_ingestion_batch(db_session, trigger="scheduled")
    assert skipped["status"] == "skipped"
    assert skipped["exit_code"] == 0

    # Enable and verify stale-first + max_profiles cap
    settings.ENABLE_BACKGROUND_INGESTION = True
    stale_inf = await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "stale_creator",
            "platform": "youtube",
            "platform_user_id": "UC0000000000000000000001",
            "follower_count": 10000,
            "has_engagement_metrics": False,
            "bio": "Old bio",
            "source": "test",
        },
        _unit_vec(1.0),
    )
    stale_inf.scraped_at = datetime.now(timezone.utc) - timedelta(days=30)
    await db_session.commit()

    calls = []

    async def _fake_ingest(_db, target_id: str, platform: str, force_refresh: bool) -> str:
        calls.append((platform, target_id, force_refresh))
        return "ok"

    res = await run_bounded_ingestion_batch(
        db_session,
        trigger="scheduled",
        discovery_candidates=[("instagram", "new1"), ("instagram", "new2"), ("instagram", "new3")],
        ingest_fn=_fake_ingest,
        max_profiles=2,
    )
    assert res["status"] == "completed"
    assert res["attempted"] == 2
    assert res["refreshed"] == 1
    assert res["discovered"] == 1
    assert calls[0] == ("youtube", "UC0000000000000000000001", True)
    assert calls[1] == ("instagram", "new1", False)

    jobs = (await db_session.execute(select(IngestionJob))).scalars().all()
    assert len(jobs) == 2
