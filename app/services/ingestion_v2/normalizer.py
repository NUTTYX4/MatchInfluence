"""UTF-8 NFKC text normalization and stable platform-identity deduplication."""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable

from app.services.ingestion_v2.interfaces import NormalizedCreatorRecord

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_utf8_text(value: str | None, max_length: int = 2000) -> str:
    """Normalize text with Unicode NFKC while preserving non-Latin scripts (Kannada, Hindi, etc.).

    Strips ASCII/Unicode control characters and supplementary-plane emoji (code points > U+FFFF)
    without stripping BMP multilingual scripts or accented Latin characters.
    """
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKC", str(value))
    cleaned_chars: list[str] = []
    for ch in normalized:
        cp = ord(ch)
        if cp > 0xFFFF:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("C") and ch not in ("\n", "\t", " "):
            continue
        cleaned_chars.append(ch)
    collapsed = _WHITESPACE_RE.sub(" ", "".join(cleaned_chars)).strip()
    if max_length > 0 and len(collapsed) > max_length:
        return collapsed[:max_length].rstrip()
    return collapsed


def canonical_dedup_key(platform: str, platform_user_id: str) -> str:
    """Build a stable deduplication key from immutable platform + platform_user_id."""
    plat = (platform or "").strip().lower()
    uid = (platform_user_id or "").strip()
    if not plat or not uid:
        raise ValueError("Both platform and platform_user_id are required for canonical_dedup_key")
    return f"{plat}:{uid}"


def deduplicate_records(
    records: Iterable[NormalizedCreatorRecord],
) -> tuple[list[NormalizedCreatorRecord], list[str]]:
    """Deduplicate records by canonical (platform, platform_user_id) identity.

    When duplicates exist, keeps the record with the most recent `provenance.collected_at`
    (or the later record when timestamps are equal or absent).
    Returns `(unique_records, duplicate_keys)`.
    """
    by_key: dict[str, NormalizedCreatorRecord] = {}
    duplicate_keys: list[str] = []

    for rec in records:
        key = canonical_dedup_key(rec.platform, rec.platform_user_id)
        if key not in by_key:
            by_key[key] = rec
            continue

        duplicate_keys.append(key)
        existing = by_key[key]
        existing_ts = existing.provenance.collected_at if existing.provenance else None
        new_ts = rec.provenance.collected_at if rec.provenance else None
        if existing_ts is None or (new_ts is not None and new_ts >= existing_ts):
            by_key[key] = rec

    return list(by_key.values()), duplicate_keys
