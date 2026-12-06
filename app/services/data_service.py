import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.influencer import Influencer, InfluencerMetricLog
from app.services.ai import validate_embedding
from app.services.scoring import ScoringEngine
from app.services.vector_sync import enqueue_vector_outbox, sync_influencer_vector

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DataIngestionService:
    @staticmethod
    async def _find_existing(
        db: AsyncSession,
        platform: str,
        username: str,
        platform_user_id: Optional[str],
    ) -> Optional[Influencer]:
        if platform_user_id:
            res = await db.execute(
                select(Influencer).where(
                    Influencer.platform == platform,
                    Influencer.platform_user_id == platform_user_id,
                )
            )
            found = res.scalar_one_or_none()
            if found:
                return found

        res = await db.execute(
            select(Influencer).where(
                Influencer.platform == platform,
                Influencer.username == username,
            )
        )
        return res.scalar_one_or_none()

    @staticmethod
    async def save_influencer(
        db: AsyncSession,
        influencer_data: dict,
        embedding: List[float],
        force_refresh: bool = False,
    ) -> Influencer:
        """
        Concurrency-safe upsert into PostgreSQL (source of truth) with recoverable
        outbox synchronization to ChromaDB. Preserves known pricing if refreshed
        source data lacks pricing. Rejects invalid/zero embeddings.
        """
        valid_embedding = validate_embedding(embedding)

        platform = str(influencer_data["platform"]).strip().lower()
        username = str(influencer_data["username"]).strip()
        platform_user_id = (
            str(influencer_data["platform_user_id"]).strip()
            if influencer_data.get("platform_user_id")
            else None
        )

        now = _utcnow()
        refresh_threshold = now - timedelta(days=settings.DATA_REFRESH_INTERVAL_DAYS)

        follower_count = max(int(influencer_data.get("follower_count") or 0), 0)
        following_count = max(int(influencer_data.get("following_count") or 0), 0)
        total_likes = max(int(influencer_data.get("total_likes") or 0), 0)
        total_comments = max(int(influencer_data.get("total_comments") or 0), 0)
        sample_size = influencer_data.get("engagement_sample_size")
        if type(sample_size) is not int or sample_size <= 0:
            sample_size = None
        metrics = ScoringEngine.calculate_metrics(
            follower_count, following_count, influencer_data.get("total_likes"),
            influencer_data.get("total_comments"),
            bool(influencer_data.get("has_engagement_metrics")), sample_size,
        )
        has_engagement = metrics["engagement_available"]
        engagement_rate = metrics["er"]

        incoming_price = influencer_data.get("price_per_post")
        currency = influencer_data.get("price_currency")
        incoming_currency = currency if currency in ("INR", "USD", "EUR", "GBP") else None
        if incoming_price is not None:
            try:
                incoming_price = float(incoming_price)
                if incoming_price <= 0:
                    incoming_price = None
            except (TypeError, ValueError):
                incoming_price = None

        existing = await DataIngestionService._find_existing(db, platform, username, platform_user_id)

        if existing is None:
            new_id = uuid.uuid4()
            db_influencer = Influencer(
                id=new_id,
                username=username,
                platform=platform,
                platform_user_id=platform_user_id,
                full_name=influencer_data.get("full_name"),
                profile_url=influencer_data.get("profile_url"),
                follower_count=follower_count,
                following_count=following_count,
                total_likes=total_likes,
                total_comments=total_comments,
                avg_views=influencer_data.get("avg_views"),
                post_count=max(int(influencer_data.get("post_count") or 0), 0),
                engagement_period_days=influencer_data.get("engagement_period_days"),
                has_engagement_metrics=has_engagement,
                engagement_sample_size=sample_size if has_engagement else None,
                price_per_post=incoming_price,
                price_currency=incoming_currency if incoming_price is not None else None,
                has_pricing=incoming_price is not None,
                bio=influencer_data.get("bio"),
                recent_posts=influencer_data.get("recent_posts"),
                niche_tags=list(influencer_data.get("niche_tags") or []),
                engagement_rate=engagement_rate,
                source=influencer_data.get("source"),
                scraped_at=now,
            )
            audit_log = InfluencerMetricLog(
                influencer_id=new_id,
                recorded_at=now,
                follower_count=follower_count,
                avg_views=db_influencer.avg_views,
                est_cpe=db_influencer.estimated_cpe,
            )
            try:
                db.add(db_influencer)
                db.add(audit_log)
                await enqueue_vector_outbox(db, new_id)
                await db.commit()
                await db.refresh(db_influencer)
                await sync_influencer_vector(db, db_influencer, embedding=valid_embedding)
                return db_influencer
            except IntegrityError:
                await db.rollback()
                existing = await DataIngestionService._find_existing(db, platform, username, platform_user_id)
                if existing is None:
                    raise

        # Update existing record only if stale or explicitly forced
        scraped_at = existing.scraped_at
        if scraped_at is not None and scraped_at.tzinfo is None:
            scraped_at = scraped_at.replace(tzinfo=timezone.utc)

        if force_refresh or scraped_at is None or scraped_at < refresh_threshold:
            existing.username = username
            if platform_user_id:
                existing.platform_user_id = platform_user_id
            existing.full_name = influencer_data.get("full_name") or existing.full_name
            existing.profile_url = influencer_data.get("profile_url") or existing.profile_url
            existing.follower_count = follower_count
            existing.following_count = following_count
            existing.total_likes = total_likes
            existing.total_comments = total_comments
            existing.avg_views = influencer_data.get("avg_views")
            existing.post_count = max(int(influencer_data.get("post_count") or 0), 0)
            existing.engagement_period_days = influencer_data.get("engagement_period_days")
            existing.has_engagement_metrics = has_engagement
            existing.engagement_sample_size = sample_size if has_engagement else None

            # Preserve known creator price if refreshed source data lacks replacement pricing
            if incoming_price is not None:
                existing.price_per_post = incoming_price
                existing.price_currency = incoming_currency
                existing.has_pricing = True
            else:
                existing.has_pricing = bool(existing.price_per_post is not None and existing.price_per_post > 0)

            existing.bio = influencer_data.get("bio")
            existing.recent_posts = influencer_data.get("recent_posts")
            existing.niche_tags = list(influencer_data.get("niche_tags") or [])
            existing.engagement_rate = engagement_rate
            existing.source = influencer_data.get("source") or existing.source
            existing.scraped_at = now

            audit_log = InfluencerMetricLog(
                influencer_id=existing.id,
                recorded_at=now,
                follower_count=follower_count,
                avg_views=existing.avg_views,
                est_cpe=existing.estimated_cpe,
            )
            db.add(audit_log)
            await enqueue_vector_outbox(db, existing.id)
            await db.commit()
            await db.refresh(existing)
            await sync_influencer_vector(db, existing, embedding=valid_embedding)

        return existing
