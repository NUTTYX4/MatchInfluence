import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import relationship

from app.models.influencer import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    niche = Column(String(200), nullable=False)
    audience = Column(String(500), nullable=False)
    budget = Column(Float, nullable=False)
    currency = Column(String(3), nullable=True)
    platform_mode = Column(String(12), nullable=False, default="any", server_default="any")
    platforms = Column(ARRAY(String(12)), nullable=False, default=list, server_default="{}")
    location = Column(String(200), nullable=True)
    revision = Column(Integer, nullable=False, default=1, server_default="1")
    target_reach = Column(Integer, nullable=False)
    brief_text = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    # Relationships
    owner = relationship("User", back_populates="campaigns")
    match_runs = relationship("MatchRun", back_populates="campaign", cascade="all, delete-orphan")
    results = relationship("MatchResult", back_populates="campaign", cascade="all, delete-orphan")


class MatchRun(Base):
    """Represents a single deterministic matching execution for idempotency and deduplicated analytics."""

    __tablename__ = "match_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=True)
    campaign_revision = Column(Integer, nullable=False, default=1, server_default="1")
    ranking_algorithm_version = Column(String(40), nullable=True)
    num_requested = Column(Integer, nullable=False, default=5)
    matches_found = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

    campaign = relationship("Campaign", back_populates="match_runs")
    results = relationship("MatchResult", back_populates="match_run", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "uq_match_runs_campaign_idempotency",
            "campaign_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )


class MatchResult(Base):
    __tablename__ = "match_results"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    match_run_id = Column(UUID(as_uuid=True), ForeignKey("match_runs.id", ondelete="CASCADE"), nullable=True, index=True)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    influencer_id = Column(UUID(as_uuid=True), ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False, index=True)
    rank = Column(Integer, nullable=False)

    # Score Breakdown
    semantic_score = Column(Float, nullable=True)
    authenticity_score = Column(Float, nullable=True)
    composite_score = Column(Float, nullable=False)
    relevance_score = Column(Float, nullable=True)
    data_confidence = Column(Float, nullable=True)
    data_confidence_tier = Column(String(16), nullable=True)
    data_quality_reasons = Column(ARRAY(Text), nullable=True)
    recommendation_evidence = Column(ARRAY(Text), nullable=True)
    cpe = Column(Float, nullable=True)

    # Constraint & Data Availability Flags
    budget_fit = Column(Boolean, nullable=True)
    reach_fit = Column(Boolean, nullable=True)
    pricing_available = Column(Boolean, nullable=False, default=False, server_default="false")
    engagement_available = Column(Boolean, nullable=False, default=True, server_default="true")

    explanation = Column(Text, nullable=True)
    explanation_source = Column(String(15), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    # Relationships
    match_run = relationship("MatchRun", back_populates="results")
    campaign = relationship("Campaign", back_populates="results")
    influencer = relationship("Influencer", back_populates="match_results")


class CampaignShortlistItem(Base):
    """Persistent, user-isolated campaign shortlist entry (CP-13A, future organization_id ready)."""

    __tablename__ = "campaign_shortlist_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    influencer_id = Column(UUID(as_uuid=True), ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    status = Column(String(24), nullable=False, default="shortlisted", server_default="shortlisted")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        Index("uq_shortlist_campaign_influencer", "campaign_id", "influencer_id", unique=True),
    )


class RecommendationFeedback(Base):
    """Persisted user feedback on creator recommendations for offline evaluation (CP-13A)."""

    __tablename__ = "recommendation_feedback"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    match_run_id = Column(UUID(as_uuid=True), ForeignKey("match_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    influencer_id = Column(UUID(as_uuid=True), ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    verdict = Column(String(24), nullable=False)  # relevant | not_a_fit | shortlisted
    reason_code = Column(String(48), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
