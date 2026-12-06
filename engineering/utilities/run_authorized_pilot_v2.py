#!/usr/bin/env python3
"""
CP-16A / CP-16B — Authorized Real Creator Pilot & Bounded Expansion CLI (50 -> 500).

Wraps `PersistedIngestionPipeline` and provider-neutral adapters
(`youtube_data_api_v3`, `instagram_graph_api`, `first_party_creator_portal`)
with mandatory written administrator approval reference enforcement, 5-domain
coverage accounting, offline ONNX embedding precomputation, idempotent upserts,
TTL deletion propagation, and interrupted-job recovery.

Zero unauthorized network scraping is performed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

import app.models.campaign  # noqa: F401
import app.models.user  # noqa: F401
from app.config import settings
from app.database import AsyncSessionLocal
from app.services.ingestion_v2.adapters import (
    FirstPartyCreatorPortalAdapter,
    InstagramGraphApiFixtureAdapter,
    YouTubeDataApiV3FixtureAdapter,
)
from app.services.ingestion_v2.compliance import get_authorized_provider_policy
from app.services.ingestion_v2.interfaces import NormalizedCreatorRecord
from app.services.ingestion_v2.pipeline import PersistedIngestionPipeline

SUPPORTED_PILOT_STAGES = (50, 100, 250, 500)
TARGET_DOMAINS = ("technology", "fashion", "food", "education", "travel")


def _load_jsonl_records(path: Path, provider_name: str, limit: int) -> list[NormalizedCreatorRecord]:
    if not path.is_file():
        raise FileNotFoundError(f"Authorized pilot input file not found: {path}")
    records: list[NormalizedCreatorRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw_line = line.strip()
        if not raw_line:
            continue
        payload = json.loads(raw_line)
        if provider_name == "youtube_data_api_v3":
            records.append(YouTubeDataApiV3FixtureAdapter.normalize(payload))
        elif provider_name == "instagram_graph_api":
            consent_ref = str(payload.get("consent_reference") or "").strip()
            records.append(InstagramGraphApiFixtureAdapter.normalize(payload, consent_reference=consent_ref))
        elif provider_name == "first_party_creator_portal":
            records.append(FirstPartyCreatorPortalAdapter.normalize(payload))
        else:
            get_authorized_provider_policy(provider_name)  # raises fail-closed ComplianceBlockedError
        if len(records) >= limit:
            break
    return records


def summarize_pilot_records(records: list[NormalizedCreatorRecord], stage: int) -> dict[str, Any]:
    domain_counts: dict[str, int] = {d: 0 for d in TARGET_DOMAINS}
    other_categories = 0
    seen_keys: set[tuple[str, str]] = set()
    duplicates = 0
    with_eng = 0
    with_rate = 0

    for rec in records:
        key = (rec.platform.lower(), rec.platform_user_id)
        if key in seen_keys:
            duplicates += 1
        seen_keys.add(key)
        cat = (rec.category or "").strip().lower()
        matched_domain = next((d for d in TARGET_DOMAINS if d in cat), None)
        if matched_domain:
            domain_counts[matched_domain] += 1
        else:
            other_categories += 1
        if rec.engagement_rate is not None:
            with_eng += 1
        if rec.verified_rate_minor_units is not None and rec.rate_currency:
            with_rate += 1

    expected_per_domain = stage // len(TARGET_DOMAINS)
    balanced = all(cnt >= expected_per_domain for cnt in domain_counts.values())
    total = len(records)
    return {
        "stage_target": stage,
        "records_loaded": total,
        "unique_creators": len(seen_keys),
        "duplicate_count": duplicates,
        "domain_counts": domain_counts,
        "other_category_count": other_categories,
        "balanced_across_5_domains": balanced,
        "completeness": {
            "with_bio": sum(1 for r in records if (r.bio or "").strip()),
            "with_engagement_rate": with_eng,
            "with_verified_rate": with_rate,
        },
    }


async def execute_pilot(args: argparse.Namespace) -> dict[str, Any]:
    approval_ref = (args.admin_approval_ref or "").strip()
    if not approval_ref:
        raise ValueError("FAIL-CLOSED: --admin-approval-ref is required before executing pilot ingestion.")

    policy = get_authorized_provider_policy(args.provider)
    settings.VECTOR_BACKEND = args.vector_backend
    settings.EMBEDDING_BACKEND = "onnx"

    records = _load_jsonl_records(args.input_jsonl, policy.provider_name, args.stage)
    summary = summarize_pilot_records(records, args.stage)
    pipeline = PersistedIngestionPipeline(max_retries=2)

    async with AsyncSessionLocal() as db:
        job_res = await pipeline.import_batch(
            db,
            provider_name=policy.provider_name,
            records=records,
            quota_units_per_record=args.quota_units_per_record,
            daily_quota_limit=args.daily_quota_limit,
            sync_vectors=not args.skip_vectors,
            trigger=f"pilot:{approval_ref}",
        )
        ttl_res: dict[str, int] | None = None
        if args.purge_expired:
            ttl_res = await pipeline.propagate_expired_deletions(db)

    return {
        "script": "run_authorized_pilot_v2.py",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "admin_approval_ref": approval_ref,
        "provider_name": policy.provider_name,
        "stage": args.stage,
        "summary": summary,
        "job_result": {
            "job_id": job_res.job_id,
            "status": job_res.status.value,
            "records_fetched": job_res.records_fetched,
            "records_deduplicated": job_res.records_deduplicated,
            "records_accepted": job_res.records_accepted,
            "records_rejected": job_res.records_rejected,
            "quota_units_spent": job_res.quota_units_spent,
            "error_count": len(job_res.errors),
        },
        "ttl_cleanup": ttl_res,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-16 Authorized 50-to-500 Creator Pilot Runner")
    parser.add_argument("--admin-approval-ref", type=str, required=False, default="", help="Written company administrator approval ID")
    parser.add_argument("--provider", type=str, required=True, help="Authorized provider key in AUTHORIZED_SOURCE_REGISTRY")
    parser.add_argument("--input-jsonl", type=Path, required=True, help="Path to normalized provider JSONL export")
    parser.add_argument("--stage", type=int, choices=SUPPORTED_PILOT_STAGES, default=50)
    parser.add_argument("--quota-units-per-record", type=int, default=1)
    parser.add_argument("--daily-quota-limit", type=int, default=None)
    parser.add_argument("--vector-backend", type=str, choices=("pgvector", "chroma"), default="pgvector")
    parser.add_argument("--skip-vectors", action="store_true")
    parser.add_argument("--purge-expired", action="store_true")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    if not (args.admin_approval_ref or "").strip():
        print("FAIL-CLOSED: --admin-approval-ref is required before executing authorized creator pilot.", file=sys.stderr)
        return 2

    report = asyncio.run(execute_pilot(args))
    text_out = json.dumps(report, indent=2)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text_out + "\n", encoding="utf-8")
    print(text_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
