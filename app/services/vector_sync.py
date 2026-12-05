import asyncio
import logging
import sys
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, get_chroma_collection
from app.models.influencer import Influencer, VectorSyncOutbox
from app.services.ai import AIEngine, validate_embedding

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_semantic_document(influencer: Influencer) -> str:
    tags = ", ".join(influencer.niche_tags or [])
    parts = [
        f"Platform: {influencer.platform}",
        f"Bio: {influencer.bio or ''}",
        f"Niche: {tags}",
        f"Recent Posts: {influencer.recent_posts or ''}",
    ]
    return " | ".join(p for p in parts if p.strip()).strip()


def upsert_vector_to_chroma(influencer: Influencer, embedding: List[float]) -> None:
    valid_vec = validate_embedding(embedding)
    col = get_chroma_collection()
    doc = build_semantic_document(influencer)
    col.upsert(
        ids=[str(influencer.id)],
        embeddings=[valid_vec],
        documents=[doc],
        metadatas=[
            {
                "username": influencer.username,
                "platform": influencer.platform,
                "niche_tags": ",".join(influencer.niche_tags or []),
            }
        ],
    )


async def enqueue_vector_outbox(db: AsyncSession, influencer_id: uuid.UUID) -> VectorSyncOutbox:
    res = await db.execute(
        select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id == influencer_id)
    )
    row = res.scalar_one_or_none()
    now = _utcnow()
    if row is None:
        row = VectorSyncOutbox(
            id=uuid.uuid4(),
            influencer_id=influencer_id,
            status="pending",
            attempts=0,
            last_error=None,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.status = "pending"
        row.last_error = None
        row.updated_at = now
    await db.flush()
    return row


async def sync_influencer_vector(
    db: AsyncSession,
    influencer: Influencer,
    embedding: Optional[List[float]] = None,
) -> bool:
    """
    Attempt to sync an influencer vector to ChromaDB and update the outbox row.
    PostgreSQL remains the source of truth; ChromaDB failures are recorded in outbox.
    """
    res = await db.execute(
        select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id == influencer.id)
    )
    outbox = res.scalar_one_or_none()
    if outbox is None:
        outbox = await enqueue_vector_outbox(db, influencer.id)

    now = _utcnow()
    try:
        vec = embedding if embedding is not None else await AIEngine.get_embedding(build_semantic_document(influencer))
        upsert_vector_to_chroma(influencer, vec)
        outbox.status = "synced"
        outbox.attempts = (outbox.attempts or 0) + 1
        outbox.last_error = None
        outbox.updated_at = now
        await db.commit()
        return True
    except Exception as exc:
        logger.error("Vector sync failed for influencer %s: %s", influencer.id, exc)
        outbox.status = "failed"
        outbox.attempts = (outbox.attempts or 0) + 1
        outbox.last_error = str(exc)[:1000]
        outbox.updated_at = now
        await db.commit()
        return False


async def reconcile_pending_vectors(db: AsyncSession, limit: int = 100) -> dict:
    """Retry all pending or failed outbox items."""
    res = await db.execute(
        select(VectorSyncOutbox)
        .where(VectorSyncOutbox.status.in_(["pending", "failed"]))
        .order_by(VectorSyncOutbox.updated_at.asc())
        .limit(limit)
    )
    rows = res.scalars().all()
    synced = 0
    failed = 0

    for row in rows:
        inf_res = await db.execute(select(Influencer).where(Influencer.id == row.influencer_id))
        inf = inf_res.scalar_one_or_none()
        if not inf:
            continue
        ok = await sync_influencer_vector(db, inf)
        if ok:
            synced += 1
        else:
            failed += 1

    return {"processed": len(rows), "synced": synced, "failed": failed}


async def rebuild_vector_index(db: AsyncSession) -> dict:
    """
    Rebuild ChromaDB from PostgreSQL (source of truth) and purge stale vector IDs.
    """
    res = await db.execute(select(Influencer))
    influencers = res.scalars().all()
    valid_ids = {str(inf.id) for inf in influencers}

    col = get_chroma_collection()
    existing = col.get(include=[])
    existing_ids = set(existing.get("ids") or [])
    stale_ids = list(existing_ids - valid_ids)
    if stale_ids:
        col.delete(ids=stale_ids)

    synced = 0
    failed = 0
    for inf in influencers:
        await enqueue_vector_outbox(db, inf.id)
        await db.commit()
        if await sync_influencer_vector(db, inf):
            synced += 1
        else:
            failed += 1

    return {
        "total_influencers": len(influencers),
        "stale_removed": len(stale_ids),
        "synced": synced,
        "failed": failed,
    }


async def _cli_main(command: str) -> int:
    async with AsyncSessionLocal() as db:
        if command == "reconcile":
            result = await reconcile_pending_vectors(db)
        elif command == "rebuild":
            result = await rebuild_vector_index(db)
        else:
            print(f"Unknown command: {command}. Use 'reconcile' or 'rebuild'.")
            return 2
    print(result)
    return 0 if result.get("failed", 0) == 0 else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "reconcile"
    sys.exit(asyncio.run(_cli_main(cmd)))
