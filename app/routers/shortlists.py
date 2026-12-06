"""
CP-13A — Persistent Campaign Shortlists, Creator Comparison & Recommendation Feedback.

All endpoints enforce strict owner_id == current_user_id isolation (returning 404
for non-existent or cross-user campaigns/items) and CSRF protection on state changes.
Commercial budget optimization remains explicitly disabled when verified creator
pricing is absent.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user_id, verify_csrf
from app.database import get_db
from app.models.campaign import (
    Campaign,
    CampaignShortlistItem,
    MatchResult,
    MatchRun,
    RecommendationFeedback,
)
from app.models.influencer import Influencer
from app.services.scoring import ScoringEngine

router = APIRouter(prefix="/campaigns", tags=["Shortlists & Workflow"])

ShortlistStatus = Literal["shortlisted", "reviewing", "approved", "rejected"]
FeedbackVerdict = Literal["relevant", "not_a_fit", "shortlisted"]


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
    # Enriched creator snapshot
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
    relevance_score: Optional[float] = None
    overall_score: Optional[float] = None
    data_confidence: float
    data_confidence_tier: str
    data_quality_reasons: list[str]
    recommendation_evidence: list[str]
    shortlist_status: Optional[str] = None
    shortlist_notes: Optional[str] = None


class CreatorComparisonResponse(BaseModel):
    campaign_id: UUID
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
    items: list[FeedbackItemResponse]


async def _get_owned_campaign(db: AsyncSession, campaign_id: UUID, owner_id: UUID) -> Campaign:
    res = await db.execute(
        select(Campaign).where(and_(Campaign.id == campaign_id, Campaign.owner_id == owner_id))
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return campaign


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
        engagement_rate=inf.engagement_rate if inf else None,
        price_per_post=inf.price_per_post if inf else None,
        price_currency=inf.price_currency if inf else None,
    )


@router.get("/{campaign_id}/shortlist", response_model=ShortlistListResponse)
async def list_campaign_shortlist(
    campaign_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    await _get_owned_campaign(db, campaign_id, current_user_id)
    rows = await db.execute(
        select(CampaignShortlistItem, Influencer)
        .join(Influencer, Influencer.id == CampaignShortlistItem.influencer_id)
        .where(
            and_(
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.owner_id == current_user_id,
            )
        )
        .order_by(CampaignShortlistItem.created_at.desc())
    )
    items = [_serialize_shortlist_item(item, inf) for item, inf in rows.all()]
    return ShortlistListResponse(campaign_id=campaign_id, total=len(items), items=items)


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
    await _get_owned_campaign(db, campaign_id, current_user_id)

    inf_res = await db.execute(select(Influencer).where(Influencer.id == payload.influencer_id))
    inf = inf_res.scalar_one_or_none()
    if inf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Influencer not found")

    existing_res = await db.execute(
        select(CampaignShortlistItem).where(
            and_(
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.influencer_id == payload.influencer_id,
                CampaignShortlistItem.owner_id == current_user_id,
            )
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing is not None:
        existing.status = payload.status
        if payload.notes is not None:
            existing.notes = payload.notes
        await db.commit()
        await db.refresh(existing)
        return _serialize_shortlist_item(existing, inf)

    item = CampaignShortlistItem(
        campaign_id=campaign_id,
        influencer_id=payload.influencer_id,
        owner_id=current_user_id,
        status=payload.status,
        notes=payload.notes,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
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
    if payload.notes is not None:
        item.notes = payload.notes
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
    """Side-by-side comparison of 2 to 4 creators for a campaign."""
    campaign = await _get_owned_campaign(db, campaign_id, current_user_id)

    inf_res = await db.execute(select(Influencer).where(Influencer.id.in_(influencer_ids)))
    infs_by_id = {inf.id: inf for inf in inf_res.scalars().all()}
    missing = [str(uid) for uid in influencer_ids if uid not in infs_by_id]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Influencer(s) not found: {', '.join(missing)}",
        )

    # Latest match run results for this campaign (if any)
    latest_run_res = await db.execute(
        select(MatchRun.id)
        .where(MatchRun.campaign_id == campaign_id)
        .order_by(MatchRun.created_at.desc())
        .limit(1)
    )
    latest_run_id = latest_run_res.scalar_one_or_none()
    results_by_inf: dict[UUID, MatchResult] = {}
    if latest_run_id is not None:
        mr_res = await db.execute(
            select(MatchResult).where(
                and_(
                    MatchResult.match_run_id == latest_run_id,
                    MatchResult.influencer_id.in_(influencer_ids),
                )
            )
        )
        results_by_inf = {mr.influencer_id: mr for mr in mr_res.scalars().all()}

    sl_res = await db.execute(
        select(CampaignShortlistItem).where(
            and_(
                CampaignShortlistItem.campaign_id == campaign_id,
                CampaignShortlistItem.owner_id == current_user_id,
                CampaignShortlistItem.influencer_id.in_(influencer_ids),
            )
        )
    )
    sl_by_inf = {s.influencer_id: s for s in sl_res.scalars().all()}

    creators: list[ComparisonCreatorItem] = []
    verified_priced_count = 0
    campaign_currency = (campaign.currency or "USD").strip().upper()
    for uid in influencer_ids:
        inf = infs_by_id[uid]
        mr = results_by_inf.get(uid)
        sl = sl_by_inf.get(uid)

        pricing_available = bool(inf.has_pricing and inf.price_per_post and inf.price_per_post > 0)
        comparable_price = bool(
            pricing_available
            and inf.price_currency
            and inf.price_currency.strip().upper() == campaign_currency
        )
        if comparable_price:
            verified_priced_count += 1
        engagement_available = bool(
            inf.has_engagement_metrics and inf.engagement_rate is not None and inf.engagement_rate >= 0
        )

        if mr is not None and mr.data_confidence is not None:
            dc_score = float(mr.data_confidence)
            dc_tier = mr.data_confidence_tier or "Medium"
            dc_reasons = list(mr.data_quality_reasons or [])
            evidence = list(mr.recommendation_evidence or [])
            rel_score = float(mr.relevance_score) if mr.relevance_score is not None else float(mr.niche_score or 0.0)
            overall = float(mr.overall_score)
        else:
            dc_score, dc_tier, dc_reasons = ScoringEngine.evaluate_data_confidence(
                bio=inf.bio,
                niche_tags=inf.niche_tags,
                recent_posts=inf.recent_posts,
                engagement_available=engagement_available,
                engagement_sample_size=inf.engagement_sample_size,
                pricing_available=pricing_available,
                comparable_price=comparable_price,
                follower_count=inf.follower_count,
                platform_user_id=inf.platform_user_id,
            )
            evidence = []
            rel_score = None
            overall = None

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
                relevance_score=rel_score,
                overall_score=overall,
                data_confidence=dc_score,
                data_confidence_tier=dc_tier,
                data_quality_reasons=dc_reasons,
                recommendation_evidence=evidence,
                shortlist_status=sl.status if sl else None,
                shortlist_notes=sl.notes if sl else None,
            )
        )

    optimizer_available = verified_priced_count >= 2
    disabled_reason = (
        None
        if optimizer_available
        else "Commercial budget optimization is disabled until at least 2 compared creators have verified rates."
    )
    return CreatorComparisonResponse(
        campaign_id=campaign_id,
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

    fb = RecommendationFeedback(
        campaign_id=campaign_id,
        match_run_id=payload.match_run_id,
        influencer_id=payload.influencer_id,
        owner_id=current_user_id,
        verdict=payload.verdict,
        reason_code=payload.reason_code,
        notes=payload.notes,
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)
    return fb


@router.get("/{campaign_id}/feedback", response_model=FeedbackListResponse)
async def list_recommendation_feedback(
    campaign_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    await _get_owned_campaign(db, campaign_id, current_user_id)
    res = await db.execute(
        select(RecommendationFeedback)
        .where(
            and_(
                RecommendationFeedback.campaign_id == campaign_id,
                RecommendationFeedback.owner_id == current_user_id,
            )
        )
        .order_by(RecommendationFeedback.created_at.desc())
    )
    items = list(res.scalars().all())
    return FeedbackListResponse(campaign_id=campaign_id, total=len(items), items=items)
