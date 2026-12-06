import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _utcnow() -> datetime:
    """Timezone-aware UTC timestamp factory."""
    return datetime.now(timezone.utc)


class Influencer(Base):
    __tablename__ = "influencers"

    # --- Identity ---
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(100), index=True, nullable=False)
    platform = Column(String(20), nullable=False, index=True)
    platform_user_id = Column(String(128), nullable=True)
    full_name = Column(String(200), nullable=True)
    profile_url = Column(String(500), nullable=True)

    # --- Metrics ---
    follower_count = Column(Integer, default=0, nullable=False)
    following_count = Column(Integer, default=0, nullable=False)
    total_likes = Column(BigInteger, default=0, nullable=False)
    total_comments = Column(BigInteger, default=0, nullable=False)
    avg_views = Column(Integer, nullable=True)
    post_count = Column(Integer, default=0, nullable=False)
    engagement_period_days = Column(Integer, nullable=True)
    engagement_sample_size = Column(Integer, nullable=True)
    has_engagement_metrics = Column(Boolean, default=True, server_default="true", nullable=False)

    # --- Financial ---
    estimated_cpe = Column(Float, nullable=True)
    price_per_post = Column(Float, nullable=True)
    price_currency = Column(String(3), nullable=True)
    has_pricing = Column(Boolean, default=False, server_default="false", nullable=False)

    # --- AI Context ---
    bio = Column(Text, nullable=True)
    recent_posts = Column(Text, nullable=True)
    niche_tags = Column(ARRAY(String), default=list)
    # Standardized as percentage (e.g. 3.5 means 3.5%), NULL when unavailable
    engagement_rate = Column(Float, nullable=True)

    # --- Metadata ---
    source = Column(String(50), nullable=True)
    scraped_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    # --- Relationships ---
    match_results = relationship("MatchResult", back_populates="influencer", cascade="all, delete-orphan")
    metric_logs = relationship("InfluencerMetricLog", back_populates="influencer", cascade="all, delete-orphan")
    vector_outbox = relationship("VectorSyncOutbox", back_populates="influencer", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("platform", "username", name="uq_influencers_platform_username"),
        Index(
            "uq_influencers_platform_user_id",
            "platform",
            "platform_user_id",
            unique=True,
            postgresql_where=text("platform_user_id IS NOT NULL"),
        ),
    )


class InfluencerMetricLog(Base):
    __tablename__ = "influencer_metric_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    influencer_id = Column(UUID(as_uuid=True), ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False, index=True)
    recorded_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    follower_count = Column(Integer, default=0, nullable=False)
    avg_views = Column(Integer, nullable=True)
    est_cpe = Column(Float, nullable=True)

    influencer = relationship("Influencer", back_populates="metric_logs")


class VectorSyncOutbox(Base):
    """Minimal recoverable outbox keeping ChromaDB eventually consistent with PostgreSQL."""

    __tablename__ = "vector_sync_outbox"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    influencer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("influencers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    status = Column(String(20), nullable=False, default="pending", index=True)  # pending | synced | failed
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    influencer = relationship("Influencer", back_populates="vector_outbox")


class IngestionJob(Base):
    """Audit history and spending-cap tracking for bounded background ingestion runs."""

    __tablename__ = "ingestion_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    trigger = Column(String(32), nullable=False, default="scheduled")  # scheduled | manual | cli
    status = Column(String(20), nullable=False, default="running", index=True)  # running | completed | failed | skipped
    profiles_attempted = Column(Integer, nullable=False, default=0)
    provider_requests_made = Column(Integer, nullable=False, default=0, server_default="0")
    billable_units_used = Column(Integer, nullable=False, default=0, server_default="0")
    profiles_refreshed = Column(Integer, nullable=False, default=0)
    profiles_discovered = Column(Integer, nullable=False, default=0)
    profiles_failed = Column(Integer, nullable=False, default=0)
    error_summary = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class EmailOutbox(Base):
    """Recoverable transactional email outbox + delivery audit state (CP4-05)."""

    __tablename__ = "email_outbox"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recipient_email = Column(String(255), nullable=False, index=True)
    email_kind = Column(String(32), nullable=False)  # email_verification | password_reset
    subject = Column(String(255), nullable=False)
    body_text = Column(Text, nullable=True)  # Stored only while pending/failed; cleared once sent
    status = Column(String(20), nullable=False, default="pending", index=True)  # pending | sent | failed
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class IngestionProviderQuota(Base):
    """Atomic persistent provider quota ledger (CP-12B)."""

    __tablename__ = "ingestion_provider_quotas"

    provider_name = Column(String(64), primary_key=True, nullable=False)
    window_date = Column(Date, primary_key=True, nullable=False)
    daily_limit = Column(Integer, nullable=False)
    used_units = Column(Integer, nullable=False, default=0, server_default="0")
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class CreatorProvenanceRecord(Base):
    """Persisted field-level provenance, retention TTL, and verified rate card metadata (CP-12B)."""

    __tablename__ = "creator_provenance_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    influencer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("influencers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_provider = Column(String(64), nullable=False)
    source_type = Column(String(32), nullable=False)
    collected_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    deletion_policy = Column(String(64), nullable=False, default="delete_on_request")
    consent_reference = Column(String(255), nullable=True)
    data_quality_status = Column(String(32), nullable=False, default="verified")
    allow_public_profile = Column(Boolean, nullable=False, default=True)
    allow_engagement_metrics = Column(Boolean, nullable=False, default=True)
    allow_contact_info = Column(Boolean, nullable=False, default=False)
    allow_pricing_data = Column(Boolean, nullable=False, default=False)
    allow_audience_demographics = Column(Boolean, nullable=False, default=False)
    allow_derivative_embeddings = Column(Boolean, nullable=False, default=True)
    verified_rate_minor_units = Column(BigInteger, nullable=True)
    verified_rate_currency = Column(String(3), nullable=True)
    rate_verified_at = Column(DateTime(timezone=True), nullable=True)
    rate_expires_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        Index("uq_creator_provenance_influencer_provider", "influencer_id", "source_provider", unique=True),
    )
