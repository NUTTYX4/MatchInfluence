"""Core provider-neutral ingestion types, error taxonomy, and quota ledger."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Protocol, runtime_checkable

SourcePlatform = Literal["youtube", "instagram", "tiktok", "first_party", "licensed_partner"]


class IngestionJobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    BLOCKED_COMPLIANCE = "blocked_compliance"
    QUOTA_EXHAUSTED = "quota_exhausted"


class ErrorCategory(str, Enum):
    TRANSIENT = "transient"
    QUOTA_EXHAUSTED = "quota_exhausted"
    COMPLIANCE_BLOCKED = "compliance_blocked"
    VALIDATION_FAILED = "validation_failed"
    AUTH_FAILED = "auth_failed"
    PERMANENT = "permanent"


class IngestionError(Exception):
    """Base classified ingestion exception."""

    def __init__(self, message: str, category: ErrorCategory, retryable: bool = False):
        super().__init__(message)
        self.category = category
        self.retryable = retryable


class TransientIngestionError(IngestionError):
    def __init__(self, message: str):
        super().__init__(message, category=ErrorCategory.TRANSIENT, retryable=True)


class QuotaExhaustedError(IngestionError):
    def __init__(self, message: str):
        super().__init__(message, category=ErrorCategory.QUOTA_EXHAUSTED, retryable=True)


class ComplianceBlockedError(IngestionError):
    def __init__(self, message: str):
        super().__init__(message, category=ErrorCategory.COMPLIANCE_BLOCKED, retryable=False)


class ValidationIngestionError(IngestionError):
    def __init__(self, message: str):
        super().__init__(message, category=ErrorCategory.VALIDATION_FAILED, retryable=False)


@dataclass(frozen=True)
class FieldPermissionPolicy:
    """Explicit field-level permissions granted by the data source agreement."""

    allow_public_profile: bool = True
    allow_engagement_metrics: bool = True
    allow_contact_info: bool = False
    allow_pricing_data: bool = False
    allow_audience_demographics: bool = False
    allow_derivative_embeddings: bool = True


@dataclass(frozen=True)
class ProvenanceMetadata:
    """Audit trail for where, when, and under what policy creator data was collected."""

    source_provider: str  # e.g. "youtube_data_api_v3", "first_party_creator_portal", "instagram_graph_api"
    source_type: Literal["official_api", "first_party_opt_in", "licensed_provider", "synthetic_fixture"]
    collected_at: datetime
    expires_at: datetime | None = None
    deletion_policy: str = "delete_on_request"
    consent_reference: str | None = None
    field_permissions: FieldPermissionPolicy = field(default_factory=FieldPermissionPolicy)


@dataclass
class NormalizedCreatorRecord:
    """Provider-neutral normalized creator record with stable platform identity."""

    platform: SourcePlatform
    platform_user_id: str  # Immutable external ID (e.g. YouTube UC... channel ID, IG business ID)
    handle: str
    display_name: str
    bio: str
    category: str | None = None
    location: str | None = None
    language_codes: list[str] = field(default_factory=list)
    followers: int | None = None
    avg_views: int | None = None
    engagement_rate: float | None = None
    verified_rate_minor_units: int | None = None
    rate_currency: str | None = None
    contact_email: str | None = None
    provenance: ProvenanceMetadata | None = None


@dataclass
class IngestionJobResult:
    """Structured summary of an ingestion run."""

    job_id: str
    provider_name: str
    status: IngestionJobStatus
    records_fetched: int = 0
    records_accepted: int = 0
    records_deduplicated: int = 0
    records_rejected: int = 0
    quota_units_spent: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None


class QuotaLedger:
    """In-memory provider quota accounting primitive with hard budget enforcement."""

    def __init__(self, provider_name: str, daily_limit: int, used_units: int = 0):
        if daily_limit <= 0:
            raise ValueError("daily_limit must be positive")
        if used_units < 0:
            raise ValueError("used_units cannot be negative")
        self.provider_name = provider_name
        self.daily_limit = daily_limit
        self.used_units = used_units

    @property
    def remaining_units(self) -> int:
        return max(0, self.daily_limit - self.used_units)

    def consume(self, units: int, operation: str = "request") -> int:
        if units < 0:
            raise ValueError("units must be non-negative")
        if self.used_units + units > self.daily_limit:
            raise QuotaExhaustedError(
                f"Provider '{self.provider_name}' quota exhausted for '{operation}': "
                f"requested {units}, remaining {self.remaining_units}/{self.daily_limit}."
            )
        self.used_units += units
        return self.remaining_units


@runtime_checkable
class CreatorSourceAdapter(Protocol):
    """Provider-neutral contract implemented by every authorized data connector."""

    provider_name: str
    platform: SourcePlatform

    def fetch_batch(
        self,
        query: str,
        limit: int,
        quota_ledger: QuotaLedger,
    ) -> list[dict[str, Any]]:
        """Fetch raw records from an authorized source while charging quota_ledger."""
        ...

    def normalize(self, raw_record: dict[str, Any]) -> NormalizedCreatorRecord:
        """Convert a provider-specific payload into a NormalizedCreatorRecord."""
        ...
