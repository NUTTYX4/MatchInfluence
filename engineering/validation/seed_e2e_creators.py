"""
Seed isolated synthetic YouTube & Instagram creators for local E2E browser verification.
Refuses to run against production environments.
"""
import asyncio
import os
import sys
import uuid

from sqlalchemy import select

import app.main  # noqa: F401
from app.config import settings
from app.database import AsyncSessionLocal, get_chroma_collection
from app.models.influencer import Influencer
from app.services.ai import AIEngine

TEST_CREATORS = [
    {
        "username": "arjun_builds",
        "platform": "YouTube",
        "bio": "Developer hardware reviews, mechanical keyboards, and ergonomic desk setups for software engineers",
        "follower_count": 215000,
        "engagement_rate": 0.048,
        "price_per_post": 2100.0,
    },
    {
        "username": "claire_codes",
        "platform": "Instagram",
        "bio": "Frontend engineering workflows, minimalist developer desks, and productivity gear",
        "follower_count": 148000,
        "engagement_rate": 0.052,
        "price_per_post": 1750.0,
    },
    {
        "username": "devdesk_daily",
        "platform": "YouTube",
        "bio": "Minimalist studio desks, keyboard sound tests, and monitor setups",
        "follower_count": 310000,
        "engagement_rate": None,
        "price_per_post": None,
    },
]


async def main() -> None:
    if settings.ENVIRONMENT.lower() == "production" or os.getenv("ENVIRONMENT", "").lower() == "production":
        print("Refusing to seed synthetic E2E fixtures in production.", file=sys.stderr)
        sys.exit(1)

    async with AsyncSessionLocal() as db:
        for item in TEST_CREATORS:
            existing = (
                await db.execute(
                    select(Influencer).where(
                        Influencer.username == item["username"],
                        Influencer.platform == item["platform"],
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                target = Influencer(
                    id=uuid.uuid4(),
                    platform_user_id=f"e2e-{item['platform'].lower()}-{item['username']}",
                    username=item["username"],
                    platform=item["platform"],
                    bio=item["bio"],
                    follower_count=item["follower_count"],
                    engagement_rate=item["engagement_rate"],
                    price_per_post=item["price_per_post"],
                )
                db.add(target)
                await db.flush()
            else:
                target = existing

            emb = await AIEngine.get_embedding(f"{target.username} {target.platform} {target.bio}")
            col = get_chroma_collection()
            col.upsert(
                ids=[str(target.id)],
                embeddings=[emb],
                metadatas=[
                    {
                        "username": target.username,
                        "platform": target.platform,
                        "follower_count": target.follower_count,
                    }
                ],
                documents=[target.bio or target.username],
            )
        await db.commit()
    print("SEEDED_E2E_CREATORS=3")


if __name__ == "__main__":
    asyncio.run(main())
