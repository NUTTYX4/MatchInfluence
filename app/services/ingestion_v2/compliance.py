"""Provider compliance, retention TTL enforcement, and deletion policy helpers."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.services.ingestion_v2.interfaces import (
    ComplianceBlockedError,
    NormalizedCreatorRecord,
)

DEFAULT_YOUTUBE_TTL_DAYS = 30
BLOCKED_PROVIDERS = frozenset({
    "unverified_scraper",
    "instagram_scraper",
    "tiktok_scraper",
    "html_scraper",
})


def apply_retention_policy(record: NormalizedCreatorRecord) -> NormalizedCreatorRecord:
    """Apply mandatory provider-specific retention TTL and deletion policies."""
    if record.provenance is None:
        raise ComplianceBlockedError("Creator record is missing provenance metadata.")

    provider = record.provenance.source_provider.strip().lower()
    if provider in BLOCKED_PROVIDERS:
        raise ComplianceBlockedError(
            f"Source provider '{record.provenance.source_provider}' is blocked by compliance policy."
        )

    prov = record.provenance
    if provider == "youtube_data_api_v3":
        max_expiry = prov.collected_at + timedelta(days=DEFAULT_YOUTUBE_TTL_DAYS)
        effective_expiry = min(prov.expires_at, max_expiry) if prov.expires_at is not None else max_expiry
        record.provenance = replace(
            prov,
            expires_at=effective_expiry,
            deletion_policy="refresh_or_delete_within_30d",
        )
    elif provider == "first_party_creator_portal":
        record.provenance = replace(
            prov,
            deletion_policy="delete_on_creator_request",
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
    """Check provider compliance, consent requirements, field permissions, and TTL."""
    violations: list[str] = []
    if record.provenance is None:
        violations.append("Missing provenance metadata.")
        if strict:
            raise ComplianceBlockedError("; ".join(violations))
        return violations

    prov = record.provenance
    provider = prov.source_provider.strip().lower()

    if provider in BLOCKED_PROVIDERS:
        violations.append(f"Blocked unauthorized provider: {prov.source_provider}")

    if provider == "youtube_data_api_v3":
        max_expiry = prov.collected_at + timedelta(days=DEFAULT_YOUTUBE_TTL_DAYS)
        if prov.expires_at is None:
            violations.append("YouTube API data requires an explicit expires_at <= 30 days.")
        elif prov.expires_at > max_expiry:
            violations.append("YouTube API data expires_at exceeds 30-day maximum retention policy.")

    if provider == "instagram_graph_api" and not prov.consent_reference:
        violations.append("Instagram Graph API ingestion requires an explicit creator OAuth consent_reference.")

    perms = prov.field_permissions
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
