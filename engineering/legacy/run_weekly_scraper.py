import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.database import AsyncSessionLocal
from app.services.batch_ingestion import run_bounded_ingestion_batch

logging.basicConfig(level=logging.INFO, format="%(asctime)s - [%(levelname)s] - %(message)s")
logger = logging.getLogger(__name__)


async def run_weekly_job() -> int:
    """
    Bounded production creator refresh & discovery job.
    Disabled by default unless ENABLE_BACKGROUND_INGESTION=true.
    """
    async with AsyncSessionLocal() as db:
        result = await run_bounded_ingestion_batch(db, trigger="scheduled")
    logger.info("Batch ingestion finished: %s", result)
    return int(result.get("exit_code", 1))


if __name__ == "__main__":
    sys.exit(asyncio.run(run_weekly_job()))
