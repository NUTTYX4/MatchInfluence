"""
CP-12A — Provider-Neutral Creator Ingestion Interfaces & Validation Primitives.

Defines contracts, UTF-8 NFKC normalization, stable platform identity deduplication,
provenance/retention compliance (including YouTube 30-day TTL), field-level
permissions, error classification, and quota accounting.

No live scraping or unauthorized data collection is performed.
"""
from app.services.ingestion_v2.interfaces import (
    ComplianceBlockedError,
    CreatorSourceAdapter,
    ErrorCategory,
    FieldPermissionPolicy,
    IngestionError,
    IngestionJobResult,
    IngestionJobStatus,
    NormalizedCreatorRecord,
    ProvenanceMetadata,
    QuotaExhaustedError,
    QuotaLedger,
    SourcePlatform,
    TransientIngestionError,
    ValidationIngestionError,
)
from app.services.ingestion_v2.normalizer import (
    canonical_dedup_key,
    deduplicate_records,
    normalize_utf8_text,
)
from app.services.ingestion_v2.compliance import (
    AUTHORIZED_SOURCE_REGISTRY,
    DEFAULT_YOUTUBE_TTL_DAYS,
    AuthorizedProviderPolicy,
    apply_retention_policy,
    get_authorized_provider_policy,
    is_record_expired,
    purge_expired_records,
    validate_record_compliance,
)
from app.services.ingestion_v2.validators import validate_normalized_record
from app.services.ingestion_v2.pipeline import PersistedIngestionPipeline, PersistentQuotaService
from app.services.ingestion_v2.adapters import (
    FirstPartyCreatorPortalAdapter,
    InstagramGraphApiFixtureAdapter,
    YouTubeDataApiV3FixtureAdapter,
)

__all__ = [
    "AUTHORIZED_SOURCE_REGISTRY",
    "AuthorizedProviderPolicy",
    "ComplianceBlockedError",
    "CreatorSourceAdapter",
    "DEFAULT_YOUTUBE_TTL_DAYS",
    "ErrorCategory",
    "FieldPermissionPolicy",
    "FirstPartyCreatorPortalAdapter",
    "IngestionError",
    "IngestionJobResult",
    "IngestionJobStatus",
    "InstagramGraphApiFixtureAdapter",
    "NormalizedCreatorRecord",
    "PersistedIngestionPipeline",
    "PersistentQuotaService",
    "ProvenanceMetadata",
    "QuotaExhaustedError",
    "QuotaLedger",
    "SourcePlatform",
    "TransientIngestionError",
    "ValidationIngestionError",
    "YouTubeDataApiV3FixtureAdapter",
    "apply_retention_policy",
    "canonical_dedup_key",
    "deduplicate_records",
    "get_authorized_provider_policy",
    "is_record_expired",
    "normalize_utf8_text",
    "purge_expired_records",
    "validate_normalized_record",
    "validate_record_compliance",
]
