"""
Fail-closed provider authorization, retention TTL enforcement, and deletion policy helpers (CP-12B).

Replaces provider-name blocklists with an explicit allowlist (`AUTHORIZED_SOURCE_REGISTRY`).
Any unknown or unlisted provider is rejected by default with `ComplianceBlockedError`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.services.ingestion_v2.interfaces import (
    ComplianceBlockedError,
    FieldPermissionPolicy,
    NormalizedCreatorRecord,
)

DEFAULT_YOUTUBE_TTL_DAYS = 30


@dataclass(frozen=True)
class AuthorizedProviderPolicy:
    provider_name: str
    allowed_platforms: frozenset[str]
    max_ttl_days: int | None
    default_deletion_policy: str
    requires_consent_reference: bool
    max_field_permissions: FieldPermissionPolicy
    default_daily_quota_units: int


AUTHORIZED_SOURCE_REGISTRY: dict[str, AuthorizedProviderPolicy] = {
    "youtube_data_api_v3": AuthorizedProviderPolicy(
        provider_name="youtube_data_api_v3",
        allowed_platforms=frozenset({"youtube"}),
        max_ttl_days=DEFAULT_YOUTUBE_TTL_DAYS,
        default_deletion_policy="refresh_or_delete_within_30d",
        requires_consent_reference=False,
        max_field_permissions=FieldPermissionPolicy(
            allow_public_profile=True,
            allow_engagement_metrics=True,
            allow_contact_info=False,
            allow_pricing_data=False,
            allow_audience_demographics=False,
            allow_derivative_embeddings=True,
        ),
        default_daily_quota_units=10_000,
    ),
    "instagram_graph_api": AuthorizedProviderPolicy(
        provider_name="instagram_graph_api",
        allowed_platforms=frozenset({"instagram"}),
        max_ttl_days=30,
        default_deletion_policy="refresh_or_delete_on_token_revoke",
        requires_consent_reference=True,
        max_field_permissions=FieldPermissionPolicy(
            allow_public_profile=True,
            allow_engagement_metrics=True,
            allow_contact_info=False,
            allow_pricing_data=False,
            allow_audience_demographics=True,
            allow_derivative_embeddings=True,
        ),
        default_daily_quota_units=5_000,
    ),
    "first_party_creator_portal": AuthorizedProviderPolicy(
        provider_name="first_party_creator_portal",
        allowed_platforms=frozenset({"youtube", "instagram", "tiktok", "first_party"}),
        max_ttl_days=365,
        default_deletion_policy="delete_on_creator_request",
        requires_consent_reference=True,
        max_field_permissions=FieldPermissionPolicy(
            allow_public_profile=True,
            allow_engagement_metrics=True,
            allow_contact_info=True,
            allow_pricing_data=True,
            allow_audience_demographics=True,
            allow_derivative_embeddings=True,
        ),
        default_daily_quota_units=50_000,
    ),
}


def get_authorized_provider_policy(provider_name: str) -> AuthorizedProviderPolicy:
    """Fail-closed lookup: raises ComplianceBlockedError for any unlisted provider."""
    key = (provider_name or "").strip().lower()
    policy = AUTHORIZED_SOURCE_REGISTRY.get(key)
    if policy is None:
        raise ComplianceBlockedError(
            f"Source provider '{provider_name}' is not in AUTHORIZED_SOURCE_REGISTRY (fail-closed)."
        )
    return policy


def apply_retention_policy(record: NormalizedCreatorRecord) -> NormalizedCreatorRecord:
    """Apply mandatory fail-closed provider retention TTL and deletion policies."""
    if record.provenance is None:
        raise ComplianceBlockedError("Creator record is missing provenance metadata.")

    policy = get_authorized_provider_policy(record.provenance.source_provider)
    prov = record.provenance

    effective_expiry = prov.expires_at
    if policy.max_ttl_days is not None:
        max_expiry = prov.collected_at + timedelta(days=policy.max_ttl_days)
        effective_expiry = min(prov.expires_at, max_expiry) if prov.expires_at is not None else max_expiry

    record.provenance = replace(
        prov,
        expires_at=effective_expiry,
        deletion_policy=policy.default_deletion_policy,
    )
    return record


def is_record_expired(record: NormalizedCreatorRecord, now: datetime | None = None) -> bool:
    """Return True if the record has passed its provenance expiration timestamp."""
    if record.provenance is None or record.provenance.expires_at is None:
        return False
    ref_now = now or datetime.now(timezone.utc)
    return ref_now >= record.provenance.expires_at


def purge_expired_records(
    records: Iterable[NormalizedCreatorRecord],
    now: datetime | None = None,
) -> tuple[list[NormalizedCreatorRecord], list[NormalizedCreatorRecord]]:
    """Partition records into `(active_records, expired_records)`."""
    ref_now = now or datetime.now(timezone.utc)
    active: list[NormalizedCreatorRecord] = []
    expired: list[NormalizedCreatorRecord] = []
    for rec in records:
        if is_record_expired(rec, now=ref_now):
            expired.append(rec)
        else:
            active.append(rec)
    return active, expired


def validate_record_compliance(
    record: NormalizedCreatorRecord,
    *,
    now: datetime | None = None,
    strict: bool = False,
) -> list[str]:
    """Fail-closed compliance check covering registry membership, platform, consent, permissions, and TTL."""
    violations: list[str] = []
    if record.provenance is None:
        violations.append("Missing provenance metadata.")
        if strict:
            raise ComplianceBlockedError("; ".join(violations))
        return violations

    prov = record.provenance
    key = (prov.source_provider or "").strip().lower()
    policy = AUTHORIZED_SOURCE_REGISTRY.get(key)
    if policy is None:
        violations.append(
            f"Unauthorized source provider '{prov.source_provider}' is not registered in AUTHORIZED_SOURCE_REGISTRY."
        )
        if strict:
            raise ComplianceBlockedError("; ".join(violations))
        return violations

    if record.platform not in policy.allowed_platforms:
        violations.append(
            f"Platform '{record.platform}' is not authorized for provider '{policy.provider_name}'."
        )

    if policy.max_ttl_days is not None:
        max_expiry = prov.collected_at + timedelta(days=policy.max_ttl_days)
        if prov.expires_at is None:
            violations.append(
                f"Provider '{policy.provider_name}' requires an explicit expires_at <= {policy.max_ttl_days} days."
            )
        elif prov.expires_at > max_expiry:
            violations.append(
                f"Provider '{policy.provider_name}' expires_at exceeds {policy.max_ttl_days}-day retention limit."
            )

    if policy.requires_consent_reference and not (prov.consent_reference or "").strip():
        violations.append(
            f"Provider '{policy.provider_name}' requires an explicit creator/account consent_reference."
        )

    perms = prov.field_permissions
    max_p = policy.max_field_permissions
    # Ensure caller permissions never exceed provider policy ceiling
    for flag in (
        "allow_public_profile",
        "allow_engagement_metrics",
        "allow_contact_info",
        "allow_pricing_data",
        "allow_audience_demographics",
        "allow_derivative_embeddings",
    ):
        if getattr(perms, flag) and not getattr(max_p, flag):
            violations.append(
                f"Requested permission '{flag}=True' exceeds authorized policy for '{policy.provider_name}'."
            )

    if not perms.allow_public_profile:
        violations.append("Public profile ingestion requires field_permissions.allow_public_profile=True.")
    if record.verified_rate_minor_units is not None and not perms.allow_pricing_data:
        violations.append("Pricing data present but field_permissions.allow_pricing_data is False.")
    if record.contact_email is not None and not perms.allow_contact_info:
        violations.append("Contact email present but field_permissions.allow_contact_info is False.")
    if record.engagement_rate is not None and not perms.allow_engagement_metrics:
        violations.append("Engagement rate present but field_permissions.allow_engagement_metrics is False.")

    if is_record_expired(record, now=now):
        violations.append("Record is already expired and must be refreshed or deleted.")

    if strict and violations:
        raise ComplianceBlockedError("; ".join(violations))
    return violations
