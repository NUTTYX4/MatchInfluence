"""
Automated verification tests for MatchInfluence V2 foundations:
- CP-11C: relevance vs data_confidence separation, UTF-8 preservation, shortlist optimizer exactness, config flags
- CP-12A: provider-neutral ingestion interfaces, UTF-8 NFKC normalizer, dedup, YouTube 30-day TTL, compliance, quota ledger
- CP-13A: persistent campaign shortlists, creator comparison, recommendation feedback, strict cross-user isolation
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import Influencer
from app.services.data_scraper.scraper import _safe_str
from app.services.ingestion_v2 import (
    ComplianceBlockedError,
    FieldPermissionPolicy,
    NormalizedCreatorRecord,
    ProvenanceMetadata,
    QuotaExhaustedError,
    QuotaLedger,
    apply_retention_policy,
    canonical_dedup_key,
    deduplicate_records,
    is_record_expired,
    normalize_utf8_text,
    purge_expired_records,
    validate_normalized_record,
    validate_record_compliance,
)
from app.services.scoring import ScoringEngine
from app.services.shortlist_optimizer import (
    ShortlistCandidate,
    filter_eligible_candidates,
    optimize_shortlist_bruteforce,
    optimize_shortlist_dp,
)


async def _register_and_login(client: AsyncClient, email: str, password: str = "StrongPass!2026") -> dict[str, str]:
    reg = await client.post("/auth/register", json={"email": email, "password": password, "full_name": "V2 Tester"})
    assert reg.status_code in (200, 201), reg.text
    login = await client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    csrf = client.cookies.get("csrf_token")
    assert csrf
    return {"X-CSRF-Token": csrf}


# ---------------------------------------------------------------------------
# CP-11C Unit Tests
# ---------------------------------------------------------------------------

def test_cp11c_config_defaults_and_flags():
    assert settings.VECTOR_BACKEND == "chroma"
    assert settings.MATCHING_ALGORITHM == "cp11_default"
    assert 0.0 < settings.MATCHING_RRF_DENSE_WEIGHT <= 1.0
    assert 0.0 <= settings.MATCHING_RRF_LEXICAL_WEIGHT <= 1.0


def test_cp11c_utf8_preserved_in_safe_str():
    kannada = "ಬೆಂಗಳೂರು ಫುಡ್ ವ್ಲಾಗರ್ — ಮೈಸೂರು ಕಾಫಿ"
    hindi = "हिंदी टेक रिव्यूअर — कैफ़े गाइड"
    accented = "Café Crème & São Paulo"
    with_emoji_and_ctrl = f"{kannada}\x00 🚀🔥"

    assert _safe_str(kannada) == kannada
    assert _safe_str(hindi) == hindi
    assert _safe_str(accented) == accented
    cleaned = _safe_str(with_emoji_and_ctrl)
    assert "ಬೆಂಗಳೂರು" in cleaned
    assert "\x00" not in cleaned
    assert "🚀" not in cleaned


def test_cp11c_data_confidence_separated_from_relevance():
    high_score, high_tier, high_reasons = ScoringEngine.evaluate_data_confidence(
        bio="Detailed board-certified dermatologist reviewing niacinamide serums and sunscreens in Bengaluru.",
        niche_tags=["skincare", "dermatology"],
        recent_posts="Tested 5 mineral sunscreens in humid weather",
        engagement_available=True,
        engagement_sample_size=24,
        pricing_available=True,
        comparable_price=True,
        follower_count=120000,
        platform_user_id="UC_DERM_001",
    )
    no_price_score, no_price_tier, no_price_reasons = ScoringEngine.evaluate_data_confidence(
        bio="Detailed board-certified dermatologist reviewing niacinamide serums and sunscreens in Bengaluru.",
        niche_tags=["skincare", "dermatology"],
        recent_posts="Tested 5 mineral sunscreens in humid weather",
        engagement_available=True,
        engagement_sample_size=24,
        pricing_available=False,
        comparable_price=False,
        follower_count=120000,
        platform_user_id="UC_DERM_001",
    )
    sparse_score, sparse_tier, sparse_reasons = ScoringEngine.evaluate_data_confidence(
        bio="",
        niche_tags=[],
        recent_posts=None,
        engagement_available=False,
        engagement_sample_size=None,
        pricing_available=False,
        comparable_price=False,
        follower_count=0,
        platform_user_id=None,
    )

    assert high_tier == "High"
    assert high_score > no_price_score > sparse_score
    assert any("rate" in r.lower() or "pricing" in r.lower() or "price" in r.lower() for r in no_price_reasons)
    assert sparse_tier == "Low"
    assert len(sparse_reasons) >= 3


def test_cp11c_shortlist_optimizer_exact_parity_and_constraints():
    # Includes an individually dominated creator (c3: cost 3000, score 400 vs c1: cost 7000, score 950)
    # that combines with c2 (cost 7000, score 1100) to hit exact budget 10000 -> total 1500 > 1350!
    candidates = [
        ShortlistCandidate("c1", "youtube", 950, 7000, "INR", ("video",)),
        ShortlistCandidate("c2", "instagram", 1100, 7000, "INR", ("reel", "video")),
        ShortlistCandidate("c3", "youtube", 400, 3000, "INR", ("video",)),
        ShortlistCandidate("c4", "youtube", 800, 6000, "INR", ("video",)),
        ShortlistCandidate("c5_unpriced", "youtube", 999, None, "INR", ("video",)),
        ShortlistCandidate("c6_wrong_currency", "youtube", 999, 1000, "USD", ("video",)),
        ShortlistCandidate("c7_wrong_deliverable", "youtube", 999, 1000, "INR", ("story",)),
    ]

    eligible, excluded_unpriced, excluded_ineligible = filter_eligible_candidates(
        candidates,
        currency="INR",
        required_platforms={"youtube", "instagram"},
        required_deliverable="video",
    )
    assert excluded_unpriced == ["c5_unpriced"]
    assert set(excluded_ineligible) == {"c6_wrong_currency", "c7_wrong_deliverable"}
    assert len(eligible) == 4

    dp_res = optimize_shortlist_dp(
        candidates,
        budget_minor=10000,
        currency="INR",
        max_creators=3,
        required_platforms={"youtube", "instagram"},
        required_deliverable="video",
    )
    bf_res = optimize_shortlist_bruteforce(
        candidates,
        budget_minor=10000,
        currency="INR",
        max_creators=3,
        required_platforms={"youtube", "instagram"},
        required_deliverable="video",
    )

    assert dp_res.total_relevance_score == bf_res.total_relevance_score == 1500
    assert dp_res.total_cost_minor == bf_res.total_cost_minor == 10000
    assert set(dp_res.selected_ids) == set(bf_res.selected_ids) == {"c2", "c3"}


# ---------------------------------------------------------------------------
# CP-12A Ingestion Interfaces & Compliance Tests
# ---------------------------------------------------------------------------

def test_cp12a_normalizer_dedup_compliance_and_quota():
    now = datetime.now(timezone.utc)
    assert normalize_utf8_text("  ಬೆಂಗಳೂರು\t\n카피 🚀  ") == "ಬೆಂಗಳೂರು 카피"
    assert canonical_dedup_key("YouTube", "UC12345") == "youtube:UC12345"

    # YouTube 30-day TTL policy
    yt_rec = NormalizedCreatorRecord(
        platform="youtube",
        platform_user_id="UC_VALID_001",
        handle="@bengaluru_coffee",
        display_name="ಬೆಂಗಳೂರು ಕಾಫಿ",
        bio="Specialty pour-over coffee guide",
        followers=45000,
        engagement_rate=4.8,
        provenance=ProvenanceMetadata(
            source_provider="youtube_data_api_v3",
            source_type="official_api",
            collected_at=now,
            expires_at=now + timedelta(days=90),  # Should be clamped to 30 days!
        ),
    )
    apply_retention_policy(yt_rec)
    assert yt_rec.provenance.expires_at == now + timedelta(days=30)
    assert validate_normalized_record(yt_rec) == []
    assert not is_record_expired(yt_rec, now=now + timedelta(days=29))
    assert is_record_expired(yt_rec, now=now + timedelta(days=31))

    active, expired = purge_expired_records([yt_rec], now=now + timedelta(days=31))
    assert active == []
    assert len(expired) == 1

    # Duplicate prevention keeps latest collected_at
    older = NormalizedCreatorRecord(
        platform="youtube",
        platform_user_id="UC_VALID_001",
        handle="@old_handle",
        display_name="Old Name",
        bio="Old bio",
        provenance=ProvenanceMetadata(
            source_provider="youtube_data_api_v3",
            source_type="official_api",
            collected_at=now - timedelta(days=2),
            expires_at=now + timedelta(days=28),
        ),
    )
    unique, dup_keys = deduplicate_records([older, yt_rec])
    assert len(unique) == 1
    assert unique[0].handle == "@bengaluru_coffee"
    assert dup_keys == ["youtube:UC_VALID_001"]

    # Unauthorized scraper blocked
    scraper_rec = NormalizedCreatorRecord(
        platform="instagram",
        platform_user_id="IG_999",
        handle="@scraped",
        display_name="Scraped",
        bio="Bio",
        provenance=ProvenanceMetadata(
            source_provider="unverified_scraper",
            source_type="synthetic_fixture",
            collected_at=now,
        ),
    )
    with pytest.raises(ComplianceBlockedError):
        validate_record_compliance(scraper_rec, strict=True)

    # Disallowed pricing field blocked by FieldPermissionPolicy
    unpermitted_price = NormalizedCreatorRecord(
        platform="first_party",
        platform_user_id="FP_1",
        handle="@creator_fp",
        display_name="Creator FP",
        bio="Bio",
        verified_rate_minor_units=50000,
        rate_currency="INR",
        provenance=ProvenanceMetadata(
            source_provider="first_party_creator_portal",
            source_type="first_party_opt_in",
            collected_at=now,
            field_permissions=FieldPermissionPolicy(allow_pricing_data=False),
        ),
    )
    violations = validate_record_compliance(unpermitted_price)
    assert any("allow_pricing_data" in v for v in violations)

    # Quota accounting
    ledger = QuotaLedger("youtube_data_api_v3", daily_limit=100)
    assert ledger.consume(40, "search.list") == 60
    assert ledger.consume(60, "channels.list") == 0
    with pytest.raises(QuotaExhaustedError):
        ledger.consume(1, "videos.list")


# ---------------------------------------------------------------------------
# CP-13A Persistent Shortlists, Comparison & Feedback API Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cp13a_shortlists_compare_feedback_and_user_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
):
    # Seed 3 creators: 2 unpriced (honest unknown pricing), 1 with verified rate
    inf_a = Influencer(
        id=uuid.uuid4(),
        username="v2_creator_a",
        full_name="Creator A",
        platform="youtube",
        platform_user_id="UC_V2_A",
        bio="Dermatologist sharing evidence-based skincare routines in Bengaluru.",
        niche_tags=["skincare", "dermatology"],
        follower_count=85000,
        engagement_rate=4.5,
        engagement_sample_size=12,
        has_engagement_metrics=True,
        price_per_post=None,
        has_pricing=False,
    )
    inf_b = Influencer(
        id=uuid.uuid4(),
        username="v2_creator_b",
        full_name="Creator B",
        platform="instagram",
        platform_user_id="IG_V2_B",
        bio="Clean beauty educator testing niacinamide and sunscreen.",
        niche_tags=["beauty"],
        follower_count=42000,
        engagement_rate=3.8,
        engagement_sample_size=8,
        has_engagement_metrics=True,
        price_per_post=None,
        has_pricing=False,
    )
    inf_c = Influencer(
        id=uuid.uuid4(),
        username="v2_creator_c",
        full_name="Creator C",
        platform="youtube",
        platform_user_id="UC_V2_C",
        bio="Skincare formulation chemist.",
        niche_tags=["skincare"],
        follower_count=65000,
        engagement_rate=5.1,
        engagement_sample_size=10,
        has_engagement_metrics=True,
        price_per_post=35000.0,
        price_currency="INR",
        has_pricing=True,
    )
    db_session.add_all([inf_a, inf_b, inf_c])
    await db_session.commit()

    # User A creates a campaign
    csrf_a = await _register_and_login(client, "v2_owner_a@example.com")
    camp_res = await client.post(
        "/campaigns",
        headers=csrf_a,
        json={
            "name": "CP-13A Skincare Launch",
            "brief_text": "Dermatologist skincare serum campaign in Bengaluru",
            "niche": "Skincare",
            "audience": "Urban skincare enthusiasts in Bengaluru",
            "target_reach": 50000,
            "budget": 100000,
            "currency": "INR",
            "target_platforms": ["youtube", "instagram"],
        },
    )
    assert camp_res.status_code == 201, camp_res.text
    camp_id = camp_res.json()["id"]

    # Add inf_a to shortlist
    add_res = await client.post(
        f"/campaigns/{camp_id}/shortlist",
        headers=csrf_a,
        json={"influencer_id": str(inf_a.id), "status": "shortlisted", "notes": "Strong clinical credibility"},
    )
    assert add_res.status_code == 201, add_res.text
    sl_item = add_res.json()
    assert sl_item["status"] == "shortlisted"
    assert sl_item["notes"] == "Strong clinical credibility"
    assert sl_item["username"] == "v2_creator_a"

    # Update shortlist item
    patch_res = await client.patch(
        f"/campaigns/{camp_id}/shortlist/{sl_item['id']}",
        headers=csrf_a,
        json={"status": "approved", "notes": "Approved for Wave 1 outreach"},
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["status"] == "approved"

    # List shortlist
    list_res = await client.get(f"/campaigns/{camp_id}/shortlist")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1

    # Compare inf_a and inf_b (both unpriced -> budget_optimizer_available MUST be False!)
    cmp_res = await client.get(
        f"/campaigns/{camp_id}/compare",
        params=[("influencer_ids", str(inf_a.id)), ("influencer_ids", str(inf_b.id))],
    )
    assert cmp_res.status_code == 200, cmp_res.text
    cmp_body = cmp_res.json()
    assert cmp_body["compared_count"] == 2
    assert cmp_body["budget_optimizer_available"] is False
    assert cmp_body["budget_optimizer_disabled_reason"] is not None
    assert cmp_body["creators"][0]["shortlist_status"] == "approved"
    assert cmp_body["creators"][0]["pricing_available"] is False
    assert cmp_body["creators"][0]["data_confidence_tier"] in ("High", "Medium", "Low")

    # Submit & list feedback
    fb_res = await client.post(
        f"/campaigns/{camp_id}/feedback",
        headers=csrf_a,
        json={
            "influencer_id": str(inf_a.id),
            "verdict": "relevant",
            "reason_code": "niche_match",
            "notes": "Exact clinical voice we want",
        },
    )
    assert fb_res.status_code == 201, fb_res.text
    fb_list = await client.get(f"/campaigns/{camp_id}/feedback")
    assert fb_list.status_code == 200
    assert fb_list.json()["total"] == 1
    assert fb_list.json()["items"][0]["verdict"] == "relevant"

    # Cross-user isolation: User B must receive 404 on every endpoint for User A's campaign
    client.cookies.clear()
    csrf_b = await _register_and_login(client, "v2_owner_b@example.com")
    assert (await client.get(f"/campaigns/{camp_id}/shortlist")).status_code == 404
    assert (
        await client.post(
            f"/campaigns/{camp_id}/shortlist",
            headers=csrf_b,
            json={"influencer_id": str(inf_b.id)},
        )
    ).status_code == 404
    assert (
        await client.patch(
            f"/campaigns/{camp_id}/shortlist/{sl_item['id']}",
            headers=csrf_b,
            json={"status": "rejected"},
        )
    ).status_code == 404
    assert (
        await client.delete(f"/campaigns/{camp_id}/shortlist/{sl_item['id']}", headers=csrf_b)
    ).status_code == 404
    assert (
        await client.get(
            f"/campaigns/{camp_id}/compare",
            params=[("influencer_ids", str(inf_a.id)), ("influencer_ids", str(inf_b.id))],
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/campaigns/{camp_id}/feedback",
            headers=csrf_b,
            json={"influencer_id": str(inf_a.id), "verdict": "not_a_fit"},
        )
    ).status_code == 404
    assert (await client.get(f"/campaigns/{camp_id}/feedback")).status_code == 404

    # Re-login User A and verify delete works
    client.cookies.clear()
    csrf_a2 = await _register_and_login(client, "v2_owner_a2@example.com")  # sanity check separate user
    client.cookies.clear()
    login_a = await client.post("/auth/login", json={"email": "v2_owner_a@example.com", "password": "StrongPass!2026"})
    assert login_a.status_code == 200
    del_res = await client.delete(
        f"/campaigns/{camp_id}/shortlist/{sl_item['id']}",
        headers={"X-CSRF-Token": client.cookies.get("csrf_token", "")},
    )
    assert del_res.status_code == 204
    assert (await client.get(f"/campaigns/{camp_id}/shortlist")).json()["total"] == 0
