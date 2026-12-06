import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, List, Optional, Tuple

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import settings
from app.database import engine as default_engine
from app.models.influencer import Influencer, IngestionJob
from app.services.data_scraper.scraper import IngestionScraperEngine

logger = logging.getLogger(__name__)

# Stable 64-bit PostgreSQL advisory lock key for MatchInfluence batch ingestion
INGESTION_ADVISORY_LOCK_KEY = 4281904412


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _count_requests_since(db: AsyncSession, since: datetime) -> int:
    """Count total provider requests (including retries) in the window to enforce spending caps."""
    res = await db.execute(
        select(
            func.coalesce(
                func.sum(
                    func.greatest(IngestionJob.provider_requests_made, IngestionJob.profiles_attempted)
                ),
                0,
            )
        ).where(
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
    deadline_seconds: Optional[float] = None,
    lock_engine: Optional[AsyncEngine] = None,
) -> dict:
    """
    Controlled, finite production batch ingestion job (EXT-08):
    - Disabled by default (`ENABLE_BACKGROUND_INGESTION=false`).
    - Acquires and releases a PostgreSQL session advisory lock on ONE dedicated connection
      held open for the full job duration (prevents pooled-connection lock loss).
    - Enforces a finite job execution deadline.
    - Counts every provider request and retry attempt against daily/monthly budgets.
    - Refreshes stale existing creators FIRST, then processes approved discovery candidates.
    - Never reports success when interrupted, timed out, or failed.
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

    bound = db.bind
    target_engine = lock_engine or (bound if isinstance(bound, AsyncEngine) else default_engine)
    deadline_sec = float(deadline_seconds if deadline_seconds is not None else settings.INGESTION_JOB_DEADLINE_SECONDS)
    deadline_mono = time.monotonic() + max(0.5, deadline_sec)

    async with target_engine.connect() as lock_conn:
        lock_res = await lock_conn.execute(
            text("SELECT pg_try_advisory_lock(:key)"),
            {"key": INGESTION_ADVISORY_LOCK_KEY},
        )
        acquired = bool(lock_res.scalar())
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
        timed_out = False

        try:
            daily_used = await _count_requests_since(db, now - timedelta(days=1))
            monthly_used = await _count_requests_since(db, now - timedelta(days=30))

            daily_remaining = max(0, settings.INGESTION_DAILY_LIMIT - daily_used)
            monthly_remaining = max(0, settings.INGESTION_MONTHLY_LIMIT - monthly_used)
            run_cap = max_profiles if max_profiles is not None else settings.INGESTION_MAX_PROFILES_PER_RUN
            request_budget = min(daily_remaining, monthly_remaining)
            profile_budget = min(run_cap, request_budget)

            if profile_budget <= 0:
                job.status = "skipped"
                job.error_summary = (
                    f"Budget exhausted (daily_used={daily_used}/{settings.INGESTION_DAILY_LIMIT}, "
                    f"monthly_used={monthly_used}/{settings.INGESTION_MONTHLY_LIMIT})."
                )
                job.finished_at = _utcnow()
                await db.commit()
                return {"status": "skipped", "exit_code": 0, "job_id": str(job.id), "reason": job.error_summary}

            stale_cutoff = now - timedelta(days=settings.DATA_REFRESH_INTERVAL_DAYS)
            stale_res = await db.execute(
                select(Influencer)
                .where((Influencer.scraped_at.is_(None)) | (Influencer.scraped_at < stale_cutoff))
                .order_by(Influencer.scraped_at.asc().nullsfirst())
                .limit(profile_budget)
            )
            stale_creators = stale_res.scalars().all()

            async def _attempt_with_backoff(target: str, platform: str, is_refresh: bool) -> bool:
                nonlocal timed_out
                for attempt in range(3):
                    if job.provider_requests_made >= request_budget:
                        errors.append(f"{platform}:{target}: provider request budget reached")
                        return False
                    remaining_time = deadline_mono - time.monotonic()
                    if remaining_time <= 0:
                        timed_out = True
                        errors.append(f"{platform}:{target}: job deadline exceeded")
                        return False

                    job.provider_requests_made += 1
                    # CP4-06: Account for provider-specific billable units (YouTube search=100 vs channel=1; Apify=1)
                    if platform == "youtube":
                        unit_cost = 1 if (target.startswith("UC") and len(target) == 24) else 101
                    else:
                        unit_cost = 1
                    job.billable_units_used = (job.billable_units_used or 0) + unit_cost
                    try:
                        await asyncio.wait_for(
                            executor(db, target, platform, is_refresh),
                            timeout=max(0.05, remaining_time),
                        )
                        return True
                    except asyncio.TimeoutError:
                        timed_out = True
                        errors.append(f"{platform}:{target}: timed out against job deadline")
                        return False
                    except Exception as exc:
                        if attempt < 2 and job.provider_requests_made < request_budget:
                            backoff = min(0.1 * (2 ** attempt), max(0.0, deadline_mono - time.monotonic()))
                            if backoff > 0:
                                await asyncio.sleep(backoff)
                        else:
                            errors.append(f"{platform}:{target}: {exc}")
                            return False
                return False

            for creator in stale_creators:
                if timed_out or job.provider_requests_made >= request_budget:
                    break
                target = creator.platform_user_id or creator.username
                job.profiles_attempted += 1
                if await _attempt_with_backoff(target, creator.platform, True):
                    job.profiles_refreshed += 1
                else:
                    job.profiles_failed += 1

            remaining_profiles = max(0, profile_budget - job.profiles_attempted)
            for platform, target in (discovery_candidates or [])[:remaining_profiles]:
                if timed_out or job.provider_requests_made >= request_budget:
                    break
                job.profiles_attempted += 1
                if await _attempt_with_backoff(target, platform, False):
                    job.profiles_discovered += 1
                else:
                    job.profiles_failed += 1

            if timed_out or (job.profiles_attempted > 0 and job.profiles_failed == job.profiles_attempted):
                job.status = "failed"
            else:
                job.status = "completed"

            job.error_summary = "; ".join(errors)[:2000] if errors else None
            job.finished_at = _utcnow()
            await db.commit()

            exit_code = 1 if job.status == "failed" else 0
            return {
                "status": job.status,
                "exit_code": exit_code,
                "job_id": str(job.id),
                "attempted": job.profiles_attempted,
                "provider_requests_made": job.provider_requests_made,
                "billable_units_used": job.billable_units_used,
                "refreshed": job.profiles_refreshed,
                "discovered": job.profiles_discovered,
                "failed": job.profiles_failed,
                "timed_out": timed_out,
            }
        except Exception as exc:
            logger.error("Batch ingestion crashed: %s", exc)
            job.status = "failed"
            job.error_summary = str(exc)[:2000]
            job.finished_at = _utcnow()
            await db.commit()
            return {"status": "failed", "exit_code": 1, "job_id": str(job.id), "reason": str(exc)}
        finally:
            try:
                await lock_conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": INGESTION_ADVISORY_LOCK_KEY},
                )
                await lock_conn.commit()
            except Exception as unlock_exc:
                logger.warning("Failed to release ingestion advisory lock: %s", unlock_exc)
