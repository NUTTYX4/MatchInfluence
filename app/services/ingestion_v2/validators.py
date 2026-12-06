"""Validation primitives for provider-neutral normalized creator records."""
from __future__ import annotations

import re

from app.services.ingestion_v2.compliance import validate_record_compliance
from app.services.ingestion_v2.interfaces import (
    NormalizedCreatorRecord,
    ValidationIngestionError,
)

_ALLOWED_PLATFORMS = frozenset({"youtube", "instagram", "tiktok", "first_party", "licensed_partner"})
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def validate_normalized_record(
    record: NormalizedCreatorRecord,
    *,
    raise_on_error: bool = False,
) -> list[str]:
    """Validate structural integrity, numeric bounds, identity, and compliance."""
    errors: list[str] = []

    if record.platform not in _ALLOWED_PLATFORMS:
        errors.append(f"Unsupported platform '{record.platform}'.")
    if not (record.platform_user_id or "").strip():
        errors.append("Stable platform_user_id is required.")
    if not (record.handle or "").strip():
        errors.append("Creator handle is required.")
    if not (record.display_name or "").strip():
        errors.append("Creator display_name is required.")

    if record.followers is not None and record.followers < 0:
        errors.append("followers cannot be negative.")
    if record.avg_views is not None and record.avg_views < 0:
        errors.append("avg_views cannot be negative.")
    if record.engagement_rate is not None and not (0.0 <= record.engagement_rate <= 100.0):
        errors.append("engagement_rate must be within [0.0, 100.0].")

    if record.verified_rate_minor_units is not None:
        if record.verified_rate_minor_units <= 0:
            errors.append("verified_rate_minor_units must be positive when provided.")
        if not record.rate_currency or not _CURRENCY_RE.match(record.rate_currency):
            errors.append("rate_currency must be a 3-letter uppercase ISO code when verified_rate_minor_units is set.")

    if record.provenance is not None and record.provenance.expires_at is not None:
        if record.provenance.expires_at <= record.provenance.collected_at:
            errors.append("provenance.expires_at must be strictly after provenance.collected_at.")

    errors.extend(validate_record_compliance(record, strict=False))

    if raise_on_error and errors:
        raise ValidationIngestionError("; ".join(errors))
    return errors
