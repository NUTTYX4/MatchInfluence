"""
CP-12B — Persisted Atomic Quota Accounting & Idempotent Batch Ingestion Pipeline.

Uses PostgreSQL `ingestion_provider_quotas`, `creator_provenance_records`, `ingestion_jobs`,
and `influencers` so quota limits cannot be bypassed across restarts or concurrent workers,
and expired records propagate deletion cleanly to the active VECTOR_BACKEND.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any, Sequence

from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.influencer import (
    CreatorProvenanceRecord,
    Influencer,
    IngestionJob,
)
from app.services.ingestion_v2.compliance import (
    apply_retention_policy,
    get_authorized_provider_policy,
    validate_record_compliance,
)
from app.services.ingestion_v2.interfaces import (
    ComplianceBlockedError,
    IngestionJobResult,
    IngestionJobStatus,
    NormalizedCreatorRecord,
    QuotaExhaustedError,
    TransientIngestionError,
    ValidationIngestionError,
)
from app.services.ingestion_v2.normalizer import deduplicate_records, normalize_utf8_text
from app.services.ingestion_v2.validators import validate_normalized_record
from app.services.vector_sync import delete_influencer_vector, enqueue_vector_outbox, sync_influencer_vector

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PersistentQuotaService:
    """Atomic PostgreSQL-backed daily quota ledger safe under concurrent workers & restarts."""

    @staticmethod
    async def reserve_units(
        db: AsyncSession,
        provider_name: str,
        units: int,
        *,
        daily_limit: int | None = None,
        window_date: date | None = None,
    ) -> tuple[int, int]:
        """Atomically reserve `units` for `provider_name` on `window_date`.

        Returns `(used_units, daily_limit)` on success or raises `QuotaExhaustedError`.
        """
        if units < 0:
            raise ValueError("units must be non-negative")
        policy = get_authorized_provider_policy(provider_name)
        eff_limit = int(daily_limit or policy.default_daily_quota_units)
        if eff_limit <= 0:
            raise ValueError("daily_limit must be positive")
        eff_date = window_date or _utcnow().date()

        # Ensure row exists atomically
        await db.execute(
            text(
                """
                INSERT INTO ingestion_provider_quotas (provider_name, window_date, daily_limit, used_units, updated_at)
                VALUES (:provider, :wdate, :dlimit, 0, NOW())
                ON CONFLICT (provider_name, window_date) DO NOTHING
                """
            ),
            {"provider": policy.provider_name, "wdate": eff_date, "dlimit": eff_limit},
        )
        # Conditional atomic increment enforces hard budget even under concurrent transactions
        res = await db.execute(
            text(
                """
                UPDATE ingestion_provider_quotas
                SET used_units = used_units + :units,
                    updated_at = NOW()
                WHERE provider_name = :provider
                  AND window_date = :wdate
                  AND used_units + :units <= daily_limit
                RETURNING used_units, daily_limit
                """
            ),
            {"provider": policy.provider_name, "wdate": eff_date, "units": units},
        )
        row = res.first()
        if row is None:
            await db.rollback()
            raise QuotaExhaustedError(
                f"Persistent quota exhausted for provider '{policy.provider_name}' on {eff_date} "
                f"(requested {units} units)."
            )
        await db.commit()
        return int(row[0]), int(row[1])


class PersistedIngestionPipeline:
    """Idempotent, fail-closed, persisted batch creator ingestion pipeline (CP-12B)."""

    def __init__(self, *, max_retries: int = 2):
        self.max_retries = max(0, int(max_retries))

    async def import_batch(
        self,
        db: AsyncSession,
        *,
        provider_name: str,
        records: Sequence[NormalizedCreatorRecord],
        quota_units_per_record: int = 1,
        daily_quota_limit: int | None = None,
        sync_vectors: bool = True,
        trigger: str = "manual",
    ) -> IngestionJobResult:
        started_at = _utcnow()
        job_row = IngestionJob(
            id=uuid.uuid4(),
            trigger=trigger,
            status="running",
            profiles_attempted=len(records),
            provider_requests_made=0,
            billable_units_used=0,
            profiles_refreshed=0,
            profiles_discovered=0,
            profiles_failed=0,
            started_at=started_at,
        )
        db.add(job_row)
        await db.commit()

        result = IngestionJobResult(
            job_id=str(job_row.id),
            provider_name=provider_name,
            status=IngestionJobStatus.RUNNING,
            records_fetched=len(records),
            started_at=started_at,
        )

        # Fail-closed provider authorization check
        try:
            get_authorized_provider_policy(provider_name)
        except ComplianceBlockedError as exc:
            result.status = IngestionJobStatus.BLOCKED_COMPLIANCE
            result.records_rejected = len(records)
            result.errors.append({"category": exc.category.value, "detail": str(exc)})
            job_row.status = "failed"
            job_row.profiles_failed = len(records)
            job_row.error_summary = str(exc)[:500]
            job_row.finished_at = _utcnow()
            await db.commit()
            result.finished_at = job_row.finished_at
            return result

        unique_records, dup_keys = deduplicate_records(records)
        result.records_deduplicated = len(dup_keys)

        for rec in unique_records:
            try:
                apply_retention_policy(rec)
                validate_record_compliance(rec, strict=True)
                validate_normalized_record(rec, raise_on_error=True)

                if quota_units_per_record > 0:
                    await PersistentQuotaService.reserve_units(
                        db,
                        provider_name=provider_name,
                        units=quota_units_per_record,
                        daily_limit=daily_quota_limit,
                    )
                    result.quota_units_spent += quota_units_per_record

                created = await self._upsert_single_with_retry(db, rec, sync_vectors=sync_vectors)
                result.records_accepted += 1
                if created:
                    job_row.profiles_discovered += 1
                else:
                    job_row.profiles_refreshed += 1
            except QuotaExhaustedError as exc:
                result.status = IngestionJobStatus.QUOTA_EXHAUSTED
                result.records_rejected += 1
                result.errors.append({"category": exc.category.value, "detail": str(exc)})
                job_row.profiles_failed += 1
                job_row.error_summary = str(exc)[:500]
                break
            except (ComplianceBlockedError, ValidationIngestionError) as exc:
                result.records_rejected += 1
                result.errors.append({"category": exc.category.value, "detail": str(exc)})
                job_row.profiles_failed += 1
            except Exception as exc:
                result.records_rejected += 1
                result.errors.append({"category": "permanent", "detail": str(exc)})
                job_row.profiles_failed += 1

        if result.status == IngestionJobStatus.RUNNING:
            if result.records_rejected == 0:
                result.status = IngestionJobStatus.COMPLETED
            elif result.records_accepted > 0:
                result.status = IngestionJobStatus.PARTIAL
            else:
                result.status = IngestionJobStatus.FAILED

        job_row.billable_units_used = result.quota_units_spent
        job_row.provider_requests_made = result.records_accepted
        job_row.status = "completed" if result.status in (IngestionJobStatus.COMPLETED, IngestionJobStatus.PARTIAL) else "failed"
        if result.errors and not job_row.error_summary:
            job_row.error_summary = "; ".join(e["detail"] for e in result.errors[:3])[:500]
        job_row.finished_at = _utcnow()
        await db.commit()
        result.finished_at = job_row.finished_at
        return result

    async def _upsert_single_with_retry(
        self,
        db: AsyncSession,
        rec: NormalizedCreatorRecord,
        *,
        sync_vectors: bool,
    ) -> bool:
        attempt = 0
        while True:
            try:
                return await self._upsert_single(db, rec, sync_vectors=sync_vectors)
            except TransientIngestionError:
                attempt += 1
                if attempt > self.max_retries:
                    raise

    async def _upsert_single(
        self,
        db: AsyncSession,
        rec: NormalizedCreatorRecord,
        *,
        sync_vectors: bool,
    ) -> bool:
        prov = rec.provenance
        assert prov is not None
        perms = prov.field_permissions

        # Idempotent lookup by stable (platform, platform_user_id)
        existing_res = await db.execute(
            select(Influencer).where(
                and_(
                    Influencer.platform == rec.platform,
                    Influencer.platform_user_id == rec.platform_user_id,
                )
            )
        )
        inf = existing_res.scalar_one_or_none()
        created = inf is None

        clean_handle = normalize_utf8_text(rec.handle, max_length=100).lstrip("@") or rec.platform_user_id[:60]
        clean_name = normalize_utf8_text(rec.display_name, max_length=200)
        clean_bio = normalize_utf8_text(rec.bio, max_length=2000)
        tags = [normalize_utf8_text(rec.category, max_length=64)] if rec.category else []

        if inf is None:
            inf = Influencer(
                id=uuid.uuid4(),
                username=clean_handle,
                platform=rec.platform,
                platform_user_id=rec.platform_user_id,
                full_name=clean_name,
                bio=clean_bio,
                niche_tags=tags,
                follower_count=int(rec.followers or 0),
                avg_views=rec.avg_views,
                engagement_rate=rec.engagement_rate if perms.allow_engagement_metrics else None,
                has_engagement_metrics=bool(perms.allow_engagement_metrics and rec.engagement_rate is not None),
                engagement_sample_size=5 if (perms.allow_engagement_metrics and rec.engagement_rate is not None) else None,
                price_per_post=(rec.verified_rate_minor_units / 100.0) if (perms.allow_pricing_data and rec.verified_rate_minor_units) else None,
                price_currency=rec.rate_currency if (perms.allow_pricing_data and rec.verified_rate_minor_units) else None,
                has_pricing=bool(perms.allow_pricing_data and rec.verified_rate_minor_units),
                source=prov.source_provider,
                scraped_at=prov.collected_at,
            )
            db.add(inf)
            await db.flush()
        else:
            inf.full_name = clean_name or inf.full_name
            inf.bio = clean_bio or inf.bio
            if tags:
                inf.niche_tags = tags
            if rec.followers is not None:
                inf.follower_count = int(rec.followers)
            if rec.avg_views is not None:
                inf.avg_views = int(rec.avg_views)
            if perms.allow_engagement_metrics and rec.engagement_rate is not None:
                inf.engagement_rate = rec.engagement_rate
                inf.has_engagement_metrics = True
            if perms.allow_pricing_data and rec.verified_rate_minor_units:
                inf.price_per_post = rec.verified_rate_minor_units / 100.0
                inf.price_currency = rec.rate_currency
                inf.has_pricing = True
            inf.source = prov.source_provider
            inf.scraped_at = prov.collected_at

        # Upsert field-level provenance record
        prov_res = await db.execute(
            select(CreatorProvenanceRecord).where(
                and_(
                    CreatorProvenanceRecord.influencer_id == inf.id,
                    CreatorProvenanceRecord.source_provider == prov.source_provider,
                )
            )
        )
        prov_row = prov_res.scalar_one_or_none()
        quality_status = "complete" if (clean_bio and (rec.followers or 0) > 0) else "partial"
        if prov_row is None:
            prov_row = CreatorProvenanceRecord(
                id=uuid.uuid4(),
                influencer_id=inf.id,
                source_provider=prov.source_provider,
                source_type=prov.source_type,
                collected_at=prov.collected_at,
                expires_at=prov.expires_at,
                deletion_policy=prov.deletion_policy,
                consent_reference=prov.consent_reference,
                data_quality_status=quality_status,
                allow_public_profile=perms.allow_public_profile,
                allow_engagement_metrics=perms.allow_engagement_metrics,
                allow_contact_info=perms.allow_contact_info,
                allow_pricing_data=perms.allow_pricing_data,
                allow_audience_demographics=perms.allow_audience_demographics,
                allow_derivative_embeddings=perms.allow_derivative_embeddings,
                verified_rate_minor_units=rec.verified_rate_minor_units if perms.allow_pricing_data else None,
                verified_rate_currency=rec.rate_currency if perms.allow_pricing_data else None,
                rate_verified_at=prov.collected_at if (perms.allow_pricing_data and rec.verified_rate_minor_units) else None,
                rate_expires_at=prov.expires_at if (perms.allow_pricing_data and rec.verified_rate_minor_units) else None,
            )
            db.add(prov_row)
        else:
            prov_row.collected_at = prov.collected_at
            prov_row.expires_at = prov.expires_at
            prov_row.deletion_policy = prov.deletion_policy
            prov_row.consent_reference = prov.consent_reference
            prov_row.data_quality_status = quality_status
            prov_row.allow_pricing_data = perms.allow_pricing_data
            prov_row.allow_derivative_embeddings = perms.allow_derivative_embeddings
            if perms.allow_pricing_data and rec.verified_rate_minor_units:
                prov_row.verified_rate_minor_units = rec.verified_rate_minor_units
                prov_row.verified_rate_currency = rec.rate_currency
                prov_row.rate_verified_at = prov.collected_at
                prov_row.rate_expires_at = prov.expires_at

        await db.commit()

        if sync_vectors and perms.allow_derivative_embeddings:
            await enqueue_vector_outbox(db, inf.id)
            await db.commit()
            await sync_influencer_vector(db, inf)

        return created

    @staticmethod
    async def propagate_expired_deletions(
        db: AsyncSession,
        *,
        now: datetime | None = None,
    ) -> dict[str, int]:
        """Propagate TTL expiration cleanly to both vector store and provenance/creator rows."""
        ref_now = now or _utcnow()
        expired_res = await db.execute(
            select(CreatorProvenanceRecord).where(
                and_(
                    CreatorProvenanceRecord.expires_at.is_not(None),
                    CreatorProvenanceRecord.expires_at <= ref_now,
                )
            )
        )
        expired_rows = expired_res.scalars().all()
        deleted_vectors = 0
        deleted_provenance = 0
        for row in expired_rows:
            await delete_influencer_vector(db, row.influencer_id)
            deleted_vectors += 1
            await db.delete(row)
            deleted_provenance += 1
        await db.commit()
        return {
            "expired_provenance_removed": deleted_provenance,
            "vectors_deleted": deleted_vectors,
        }
