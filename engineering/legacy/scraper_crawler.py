"""
Deprecated unbounded crawler entrypoint replaced by bounded batch ingestion.
Delegates to `app.services.batch_ingestion.run_bounded_ingestion_batch`.
"""
import asyncio
import sys

from app.database import AsyncSessionLocal
from app.services.batch_ingestion import run_bounded_ingestion_batch


async def main() -> int:
    async with AsyncSessionLocal() as db:
        result = await run_bounded_ingestion_batch(db, trigger="cli")
    print(result)
    return int(result.get("exit_code", 1))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
