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
