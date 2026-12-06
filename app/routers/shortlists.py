"""
CP-13A / CP-13B — Persistent Campaign Shortlists, Creator Comparison & Recommendation Feedback.

Guarantees:
- Strict `owner_id == current_user_id` isolation (404 on cross-user access) & CSRF checks.
- Atomic conflict-safe shortlist upsert (`ON CONFLICT DO UPDATE`) safe under concurrency.
- Explicit note clearing (`notes: null` or `""` clears persisted notes via `model_fields_set`).
- Pagination (`limit`, `offset`) and per-campaign shortlist / mutation rate bounds.
- Comparison scores strictly tied to the CURRENT `campaign.revision` (`current` | `outdated` | `unavailable`).
- Never treats `has_pricing` alone as a verified commercial rate; requires verified, current,
  same-currency rate card provenance before enabling the budget optimizer.
- Feedback validates `(campaign_id, match_run_id, influencer_id)` referential alignment.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user_id, rate_limiter, verify_csrf
from app.database import get_db
from app.models.campaign import (
    Campaign,
    CampaignShortlistItem,
    MatchResult,
    MatchRun,
    RecommendationFeedback,
)
from app.models.influencer import CreatorProvenanceRecord, Influencer
from app.services.scoring import ScoringEngine

router = APIRouter(prefix="/campaigns", tags=["Shortlists & Workflow"])

ShortlistStatus = Literal["shortlisted", "reviewing", "approved", "rejected"]
FeedbackVerdict = Literal["relevant", "not_a_fit", "shortlisted"]
ScoreStatus = Literal["current", "outdated", "unavailable"]

MAX_SHORTLIST_ITEMS_PER_CAMPAIGN = 200


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ShortlistCreateRequest(BaseModel):
    influencer_id: UUID
    status: ShortlistStatus = "shortlisted"
    notes: Optional[str] = Field(default=None, max_length=2000)


class ShortlistUpdateRequest(BaseModel):
    status: Optional[ShortlistStatus] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class ShortlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    campaign_id: UUID
    influencer_id: UUID
    status: str
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    username: Optional[str] = None
    full_name: Optional[str] = None
    platform: Optional[str] = None
    follower_count: Optional[int] = None
    engagement_rate: Optional[float] = None
    price_per_post: Optional[float] = None
    price_currency: Optional[str] = None


class ShortlistListResponse(BaseModel):
    campaign_id: UUID
    total: int
    limit: int
    offset: int
    items: list[ShortlistItemResponse]


class ComparisonCreatorItem(BaseModel):
    influencer_id: UUID
    username: str
    full_name: Optional[str] = None
    platform: str
    niche_tags: list[str]
    follower_count: int
    engagement_rate: Optional[float] = None
    engagement_available: bool
    price_per_post: Optional[float] = None
    price_currency: Optional[str] = None
    pricing_available: bool
    verified_rate_available: bool
    verified_rate_minor_units: Optional[int] = None
    verified_rate_currency: Optional[str] = None
    score_status: ScoreStatus
    score_status_note: Optional[str] = None
    relevance_score: Optional[float] = None
    overall_score: Optional[float] = None
    data_confidence: float
    data_confidence_tier: str
    data_quality_reasons: list[str]
    recommendation_evidence: list[str]
    data_freshness: Optional[str] = None
    missing_information: list[str]
    shortlist_status: Optional[str] = None
    shortlist_notes: Optional[str] = None


class CreatorComparisonResponse(BaseModel):
    campaign_id: UUID
    campaign_revision: int
    compared_count: int
    budget_optimizer_available: bool
    budget_optimizer_disabled_reason: Optional[str] = None
    creators: list[ComparisonCreatorItem]


class FeedbackCreateRequest(BaseModel):
    influencer_id: UUID
    match_run_id: Optional[UUID] = None
    verdict: FeedbackVerdict
    reason_code: Optional[str] = Field(default=None, max_length=48)
    notes: Optional[str] = Field(default=None, max_length=2000)


class FeedbackItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    campaign_id: UUID
    match_run_id: Optional[UUID] = None
    influencer_id: UUID
    verdict: str
    reason_code: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class FeedbackListResponse(BaseModel):
    campaign_id: UUID
    total: int
    limit: int
    offset: int
    items: list[FeedbackItemResponse]


async def _get_owned_campaign(db: AsyncSession, campaign_id: UUID, owner_id: UUID) -> Campaign:
    res = await db.execute(
        select(Campaign).where(and_(Campaign.id == campaign_id, Campaign.owner_id == owner_id))
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return campaign


def _normalize_notes(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped if stripped else None


def _serialize_shortlist_item(
    item: CampaignShortlistItem,
    inf: Influencer | None,
) -> ShortlistItemResponse:
    return ShortlistItemResponse(
        id=item.id,
        campaign_id=item.campaign_id,
        influencer_id=item.influencer_id,
        status=item.status,
        notes=item.notes,
        created_at=item.created_at,
        updated_at=item.updated_at,
        username=inf.username if inf else None,
        full_name=inf.full_name if inf else None,
        platform=inf.platform if inf else None,
        follower_count=inf.follower_count if inf else None,
        engagement_rate=inf.engagement_rate if (inf and inf.engagement_sample_size and inf.has_engagement_metrics) else None,
        price_per_post=inf.price_per_post if inf else None,
        price_currency=inf.price_currency if inf else None,
    )


@router.get("/{campaign_id}/shortlist", response_model=ShortlistListResponse)
async def list_campaign_shortlist(
    campaign_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    await _get_owned_campaign(db, campaign_id, current_user_id)
    base_where = and_(
        CampaignShortlistItem.campaign_id == campaign_id,
        CampaignShortlistItem.owner_id == current_user_id,
    )
    total = int(
        (await db.execute(select(func.count()).select_from(CampaignShortlistItem).where(base_where))).scalar() or 0
    )
    rows = await db.execute(
        select(CampaignShortlistItem, Influencer)
        .join(Influencer, Influencer.id == CampaignShortlistItem.influencer_id)
        .where(base_where)
        .order_by(CampaignShortlistItem.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [_serialize_shortlist_item(item, inf) for item, inf in rows.all()]
    return ShortlistListResponse(
        campaign_id=campaign_id,
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )


@router.post(
    "/{campaign_id}/shortlist",
    response_model=ShortlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_to_campaign_shortlist(
    campaign_id: UUID,
    payload: ShortlistCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"shortlist-write:user:{current_user_id}", max_requests=120, window_seconds=300)
    await _get_owned_campaign(db, campaign_id, current_user_id)

    inf_res = await db.execute(select(Influencer).where(Influencer.id == payload.influencer_id))
    inf = inf_res.scalar_one_or_none()
    if inf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Influencer not found")

    # Enforce per-campaign shortlist cap (for new entries)
    existing_count = int(
        (
            await db.execute(
                select(func.count())
                .select_from(CampaignShortlistItem)
                .where(
                    and_(
                        CampaignShortlistItem.campaign_id == campaign_id,
                        CampaignShortlistItem.owner_id == current_user_id,
                    )
                )
            )
        ).scalar()
        or 0
    )
    already_exists = (
        await db.execute(
            select(CampaignShortlistItem.id).where(
                and_(
                    CampaignShortlistItem.campaign_id == campaign_id,
                    CampaignShortlistItem.influencer_id == payload.influencer_id,
                )
            )
        )
    ).scalar_one_or_none() is not None

    if not already_exists and existing_count >= MAX_SHORTLIST_ITEMS_PER_CAMPAIGN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Shortlist limit of {MAX_SHORTLIST_ITEMS_PER_CAMPAIGN} creators per campaign reached.",
        )

    now = _utcnow()
    clean_notes = _normalize_notes(payload.notes)
    update_set: dict = {"status": payload.status, "updated_at": now}
    if "notes" in payload.model_fields_set:
        update_set["notes"] = clean_notes

    stmt = (
        pg_insert(CampaignShortlistItem)
        .values(
            id=uuid.uuid4(),
            campaign_id=campaign_id,
            influencer_id=payload.influencer_id,
            owner_id=current_user_id,
            status=payload.status,
            notes=clean_notes,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["campaign_id", "influencer_id"],
            set_=update_set,
        )
        .returning(CampaignShortlistItem.id)
    )
    item_id = (await db.execute(stmt)).scalar_one()
    await db.commit()

    item = (
        await db.execute(select(CampaignShortlistItem).where(CampaignShortlistItem.id == item_id))
    ).scalar_one()
    return _serialize_shortlist_item(item, inf)


@router.patch("/{campaign_id}/shortlist/{item_id}", response_model=ShortlistItemResponse)
async def update_campaign_shortlist_item(
    campaign_id: UUID,
    item_id: UUID,
    payload: ShortlistUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"shortlist-write:user:{current_user_id}", max_requests=120, window_seconds=300)
    await _get_owned_campaign(db, campaign_id, current_user_id)

    res = await db.execute(
        select(CampaignShortlistItem, Influencer)
        .join(Influencer, Influencer.id == CampaignShortlistItem.influencer_id)
        .where(
            and_(
                CampaignShortlistItem.id == item_id,
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.owner_id == current_user_id,
            )
        )
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shortlist item not found")
    item, inf = row

    if payload.status is not None:
        item.status = payload.status
    # Explicitly distinguish omitted `notes` from `notes: null` or `notes: ""` (clears note!)
    if "notes" in payload.model_fields_set:
        item.notes = _normalize_notes(payload.notes)
    item.updated_at = _utcnow()
    await db.commit()
    await db.refresh(item)
    return _serialize_shortlist_item(item, inf)


@router.delete("/{campaign_id}/shortlist/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_campaign_shortlist_item(
    campaign_id: UUID,
    item_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"shortlist-write:user:{current_user_id}", max_requests=120, window_seconds=300)
    await _get_owned_campaign(db, campaign_id, current_user_id)

    res = await db.execute(
        select(CampaignShortlistItem).where(
            and_(
                CampaignShortlistItem.id == item_id,
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.owner_id == current_user_id,
            )
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shortlist item not found")
    await db.delete(item)
    await db.commit()
    return None


@router.get("/{campaign_id}/compare", response_model=CreatorComparisonResponse)
async def compare_campaign_creators(
    campaign_id: UUID,
    influencer_ids: list[UUID] = Query(..., min_length=2, max_length=4),
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    """Side-by-side comparison of 2 to 4 distinct creators for a campaign's current revision."""
    campaign = await _get_owned_campaign(db, campaign_id, current_user_id)
    dedup_ids = list(dict.fromkeys(influencer_ids))
    if len(dedup_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least 2 distinct creators are required for comparison.",
        )

    inf_res = await db.execute(select(Influencer).where(Influencer.id.in_(dedup_ids)))
    infs_by_id = {inf.id: inf for inf in inf_res.scalars().all()}
    missing = [str(uid) for uid in dedup_ids if uid not in infs_by_id]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Influencer(s) not found: {', '.join(missing)}",
        )

    # Current-revision match run only (never silently display outdated scores as current)
    current_run_res = await db.execute(
        select(MatchRun.id)
        .where(
            and_(
                MatchRun.campaign_id == campaign_id,
                MatchRun.campaign_revision == campaign.revision,
            )
        )
        .order_by(MatchRun.created_at.desc())
        .limit(1)
    )
    current_run_id = current_run_res.scalar_one_or_none()

    any_older_run = False
    if current_run_id is None:
        older_run_id = (
            await db.execute(
                select(MatchRun.id)
                .where(MatchRun.campaign_id == campaign_id)
                .order_by(MatchRun.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        any_older_run = older_run_id is not None

    results_by_inf: dict[UUID, MatchResult] = {}
    if current_run_id is not None:
        mr_res = await db.execute(
            select(MatchResult).where(
                and_(
                    MatchResult.match_run_id == current_run_id,
                    MatchResult.influencer_id.in_(dedup_ids),
                )
            )
        )
        results_by_inf = {mr.influencer_id: mr for mr in mr_res.scalars().all()}

    sl_res = await db.execute(
        select(CampaignShortlistItem).where(
            and_(
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.owner_id == current_user_id,
                CampaignShortlistItem.influencer_id.in_(dedup_ids),
            )
        )
    )
    sl_by_inf = {s.influencer_id: s for s in sl_res.scalars().all()}

    # Provenance & verified current rate cards
    prov_res = await db.execute(
        select(CreatorProvenanceRecord).where(CreatorProvenanceRecord.influencer_id.in_(dedup_ids))
    )
    prov_by_inf: dict[UUID, list[CreatorProvenanceRecord]] = {}
    for p in prov_res.scalars().all():
        prov_by_inf.setdefault(p.influencer_id, []).append(p)

    now = _utcnow()
    creators: list[ComparisonCreatorItem] = []
    verified_priced_count = 0
    campaign_currency = (campaign.currency or "USD").strip().upper()

    for uid in dedup_ids:
        inf = infs_by_id[uid]
        mr = results_by_inf.get(uid)
        sl = sl_by_inf.get(uid)
        provs = prov_by_inf.get(uid, [])

        # Strict verified commercial rate card check (do NOT rely on has_pricing alone)
        verified_card = next(
            (
                p
                for p in provs
                if p.allow_pricing_data
                and p.verified_rate_minor_units is not None
                and p.verified_rate_minor_units > 0
                and p.verified_rate_currency
                and p.verified_rate_currency.strip().upper() == campaign_currency
                and p.rate_verified_at is not None
                and (p.rate_expires_at is None or p.rate_expires_at > now)
            ),
            None,
        )
        verified_rate_available = verified_card is not None
        if verified_rate_available:
            verified_priced_count += 1

        pricing_available = bool(inf.has_pricing and inf.price_per_post and inf.price_per_post > 0)
        comparable_price = bool(
            pricing_available
            and inf.price_currency
            and inf.price_currency.strip().upper() == campaign_currency
        )
        engagement_available = bool(
            inf.engagement_sample_size
            and inf.has_engagement_metrics
            and inf.engagement_rate is not None
            and inf.engagement_rate >= 0
        )

        if mr is not None:
            score_status: ScoreStatus = "current"
            score_status_note = None
            rel_score = float(mr.relevance_score) if mr.relevance_score is not None else float(mr.semantic_score or 0.0)
            overall = float(mr.composite_score)
            dc_score = float(mr.data_confidence) if mr.data_confidence is not None else None
            dc_tier = mr.data_confidence_tier
            dc_reasons = list(mr.data_quality_reasons or [])
            evidence = list(mr.recommendation_evidence or [])
        elif any_older_run:
            score_status = "outdated"
            score_status_note = "Campaign brief changed since the last match run; re-run matching to refresh scores."
            rel_score = None
            overall = None
            dc_score = None
            dc_tier = None
            dc_reasons = []
            evidence = []
        else:
            score_status = "unavailable"
            score_status_note = "No recommendation score for this creator on the current campaign revision."
            rel_score = None
            overall = None
            dc_score = None
            dc_tier = None
            dc_reasons = []
            evidence = []

        if dc_score is None or dc_tier is None:
            dc_score, dc_tier, dc_reasons = ScoringEngine.evaluate_data_confidence(
                bio=inf.bio,
                niche_tags=inf.niche_tags,
                recent_posts=inf.recent_posts,
                engagement_available=engagement_available,
                engagement_sample_size=inf.engagement_sample_size,
                pricing_available=verified_rate_available or pricing_available,
                comparable_price=verified_rate_available or comparable_price,
                follower_count=inf.follower_count,
                platform_user_id=inf.platform_user_id,
            )

        missing_info: list[str] = []
        if not verified_rate_available:
            missing_info.append("Verified commercial rate card unavailable")
        if not engagement_available:
            missing_info.append("Sampled post engagement unavailable")
        if not (inf.bio or "").strip():
            missing_info.append("Creator biography missing")
        if not inf.niche_tags:
            missing_info.append("Topic tags missing")

        freshness_dt = max(
            [d for d in ([p.collected_at for p in provs] + [inf.scraped_at, inf.updated_at]) if d is not None],
            default=None,
        )

        creators.append(
            ComparisonCreatorItem(
                influencer_id=inf.id,
                username=inf.username,
                full_name=inf.full_name,
                platform=inf.platform,
                niche_tags=list(inf.niche_tags or []),
                follower_count=int(inf.follower_count or 0),
                engagement_rate=inf.engagement_rate if engagement_available else None,
                engagement_available=engagement_available,
                price_per_post=inf.price_per_post if pricing_available else None,
                price_currency=inf.price_currency if pricing_available else None,
                pricing_available=pricing_available,
                verified_rate_available=verified_rate_available,
                verified_rate_minor_units=int(verified_card.verified_rate_minor_units) if verified_card else None,
                verified_rate_currency=verified_card.verified_rate_currency if verified_card else None,
                score_status=score_status,
                score_status_note=score_status_note,
                relevance_score=rel_score,
                overall_score=overall,
                data_confidence=dc_score,
                data_confidence_tier=dc_tier,
                data_quality_reasons=dc_reasons,
                recommendation_evidence=evidence,
                data_freshness=freshness_dt.isoformat() if freshness_dt else None,
                missing_information=missing_info,
                shortlist_status=sl.status if sl else None,
                shortlist_notes=sl.notes if sl else None,
            )
        )

    optimizer_available = verified_priced_count >= 2
    disabled_reason = (
        None
        if optimizer_available
        else "Commercial budget optimization is disabled until at least 2 compared creators have verified, current, same-currency rate cards."
    )
    return CreatorComparisonResponse(
        campaign_id=campaign_id,
        campaign_revision=campaign.revision,
        compared_count=len(creators),
        budget_optimizer_available=optimizer_available,
        budget_optimizer_disabled_reason=disabled_reason,
        creators=creators,
    )


@router.post(
    "/{campaign_id}/feedback",
    response_model=FeedbackItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_recommendation_feedback(
    campaign_id: UUID,
    payload: FeedbackCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"feedback-write:user:{current_user_id}", max_requests=120, window_seconds=300)
    await _get_owned_campaign(db, campaign_id, current_user_id)

    inf_res = await db.execute(select(Influencer.id).where(Influencer.id == payload.influencer_id))
    if inf_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Influencer not found")

    if payload.match_run_id is not None:
        mr_res = await db.execute(
            select(MatchRun.id).where(
                and_(MatchRun.id == payload.match_run_id, MatchRun.campaign_id == campaign_id)
            )
        )
        if mr_res.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match run not found for campaign")

        # Verify creator was actually included in the referenced match run
        in_run = (
            await db.execute(
                select(MatchResult.id).where(
                    and_(
                        MatchResult.match_run_id == payload.match_run_id,
                        MatchResult.influencer_id == payload.influencer_id,
                    )
                )
            )
        ).scalar_one_or_none()
        if in_run is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Referenced creator is not part of the specified match run.",
            )

    fb = RecommendationFeedback(
        campaign_id=campaign_id,
        match_run_id=payload.match_run_id,
        influencer_id=payload.influencer_id,
        owner_id=current_user_id,
        verdict=payload.verdict,
        reason_code=payload.reason_code,
        notes=_normalize_notes(payload.notes),
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)
    return fb


@router.get("/{campaign_id}/feedback", response_model=FeedbackListResponse)
async def list_recommendation_feedback(
    campaign_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    await _get_owned_campaign(db, campaign_id, current_user_id)
    base_where = and_(
        RecommendationFeedback.campaign_id == campaign_id,
        RecommendationFeedback.owner_id == current_user_id,
    )
    total = int(
        (await db.execute(select(func.count()).select_from(RecommendationFeedback).where(base_where))).scalar() or 0
    )
    res = await db.execute(
        select(RecommendationFeedback)
        .where(base_where)
        .order_by(RecommendationFeedback.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(res.scalars().all())
    return FeedbackListResponse(
        campaign_id=campaign_id,
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )
