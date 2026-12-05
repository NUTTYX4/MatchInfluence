import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, List, Optional, Tuple

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import Influencer, IngestionJob
from app.services.data_scraper.scraper import IngestionScraperEngine

logger = logging.getLogger(__name__)

# Stable 64-bit PostgreSQL advisory lock key for MatchInfluence batch ingestion
INGESTION_ADVISORY_LOCK_KEY = 4281904412


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _try_acquire_advisory_lock(db: AsyncSession) -> bool:
    """Prevent overlapping scheduled batch runs using PostgreSQL session advisory lock."""
    res = await db.execute(
        text("SELECT pg_try_advisory_lock(:key)"),
        {"key": INGESTION_ADVISORY_LOCK_KEY},
    )
    return bool(res.scalar())


async def _release_advisory_lock(db: AsyncSession) -> None:
    try:
        await db.execute(
            text("SELECT pg_advisory_unlock(:key)"),
            {"key": INGESTION_ADVISORY_LOCK_KEY},
        )
    except Exception as exc:
        logger.warning("Failed to release ingestion advisory lock: %s", exc)


async def _count_attempted_since(db: AsyncSession, since: datetime) -> int:
    res = await db.execute(
        select(func.coalesce(func.sum(IngestionJob.profiles_attempted), 0)).where(
            IngestionJob.started_at >= since,
            IngestionJob.status.in_(["running", "completed", "failed"]),
        )
    )
    return int(res.scalar() or 0)


async def run_bounded_ingestion_batch(
    db: AsyncSession,
    trigger: str = "scheduled",
    discovery_candidates: Optional[List[Tuple[str, str]]] = None,
    ingest_fn: Optional[Callable[[AsyncSession, str, str, bool], Awaitable[str]]] = None,
    max_profiles: Optional[int] = None,
) -> dict:
    """
    Controlled, finite production batch ingestion job:
    - Disabled by default (`ENABLE_BACKGROUND_INGESTION=false`).
    - Acquires PostgreSQL advisory lock to prevent overlapping runs.
    - Enforces per-run, daily, and monthly profile caps.
    - Refreshes stale existing creators FIRST, then processes approved discovery candidates.
    - Applies exponential backoff on transient failures and records IngestionJob history.
    """
    now = _utcnow()
    if not settings.ENABLE_BACKGROUND_INGESTION:
        job = IngestionJob(
            id=uuid.uuid4(),
            trigger=trigger,
            status="skipped",
            error_summary="Background ingestion is disabled (ENABLE_BACKGROUND_INGESTION=false).",
            started_at=now,
            finished_at=now,
        )
        db.add(job)
        await db.commit()
        return {"status": "skipped", "exit_code": 0, "job_id": str(job.id), "reason": job.error_summary}

    acquired = await _try_acquire_advisory_lock(db)
    if not acquired:
        job = IngestionJob(
            id=uuid.uuid4(),
            trigger=trigger,
            status="skipped",
            error_summary="Another ingestion job is currently running (advisory lock busy).",
            started_at=now,
            finished_at=now,
        )
        db.add(job)
        await db.commit()
        return {"status": "skipped", "exit_code": 2, "job_id": str(job.id), "reason": job.error_summary}

    job = IngestionJob(
        id=uuid.uuid4(),
        trigger=trigger,
        status="running",
        started_at=now,
    )
    db.add(job)
    await db.commit()

    executor = ingest_fn or IngestionScraperEngine.coordinate_live_ingestion
    errors: List[str] = []

    try:
        daily_used = await _count_attempted_since(db, now - timedelta(days=1))
        monthly_used = await _count_attempted_since(db, now - timedelta(days=30))

        daily_remaining = max(0, settings.INGESTION_DAILY_LIMIT - daily_used)
        monthly_remaining = max(0, settings.INGESTION_MONTHLY_LIMIT - monthly_used)
        run_cap = max_profiles if max_profiles is not None else settings.INGESTION_MAX_PROFILES_PER_RUN
        budget = min(run_cap, daily_remaining, monthly_remaining)

        if budget <= 0:
            job.status = "skipped"
            job.error_summary = (
                f"Budget exhausted (daily_used={daily_used}/{settings.INGESTION_DAILY_LIMIT}, "
                f"monthly_used={monthly_used}/{settings.INGESTION_MONTHLY_LIMIT})."
            )
            job.finished_at = _utcnow()
            await db.commit()
            return {"status": "skipped", "exit_code": 0, "job_id": str(job.id), "reason": job.error_summary}

        # 1. Refresh stale existing creators first
        stale_cutoff = now - timedelta(days=settings.DATA_REFRESH_INTERVAL_DAYS)
        stale_res = await db.execute(
            select(Influencer)
            .where((Influencer.scraped_at.is_(None)) | (Influencer.scraped_at < stale_cutoff))
            .order_by(Influencer.scraped_at.asc().nullsfirst())
            .limit(budget)
        )
        stale_creators = stale_res.scalars().all()

        async def _attempt_with_backoff(target: str, platform: str, is_refresh: bool) -> bool:
            for attempt in range(3):
                try:
                    await executor(db, target, platform, is_refresh)
                    return True
                except Exception as exc:
                    if attempt < 2:
                        await asyncio.sleep(0.1 * (2 ** attempt))
                    else:
                        errors.append(f"{platform}:{target}: {exc}")
                        return False
            return False

        for creator in stale_creators:
            target = creator.platform_user_id or creator.username
            job.profiles_attempted += 1
            if await _attempt_with_backoff(target, creator.platform, True):
                job.profiles_refreshed += 1
            else:
                job.profiles_failed += 1

        # 2. Discover new creators within remaining run budget
        remaining = budget - job.profiles_attempted
        for platform, target in (discovery_candidates or [])[:remaining]:
            job.profiles_attempted += 1
            if await _attempt_with_backoff(target, platform, False):
                job.profiles_discovered += 1
            else:
                job.profiles_failed += 1

        job.status = "failed" if (job.profiles_attempted > 0 and job.profiles_failed == job.profiles_attempted) else "completed"
        job.error_summary = "; ".join(errors)[:2000] if errors else None
        job.finished_at = _utcnow()
        await db.commit()

        exit_code = 1 if job.status == "failed" else 0
        return {
            "status": job.status,
            "exit_code": exit_code,
            "job_id": str(job.id),
            "attempted": job.profiles_attempted,
            "refreshed": job.profiles_refreshed,
            "discovered": job.profiles_discovered,
            "failed": job.profiles_failed,
        }
    except Exception as exc:
        logger.error("Batch ingestion crashed: %s", exc)
        job.status = "failed"
        job.error_summary = str(exc)[:2000]
        job.finished_at = _utcnow()
        await db.commit()
        return {"status": "failed", "exit_code": 1, "job_id": str(job.id), "reason": str(exc)}
    finally:
        await _release_advisory_lock(db)
