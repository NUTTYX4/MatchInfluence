import asyncio
from functools import partial
from typing import Callable, TypeVar

from app.config import settings

T = TypeVar("T")
_shared_slots: asyncio.Semaphore | None = None


async def run_cpu_bound(slots: asyncio.Semaphore, work: Callable[..., T], *args) -> T:
    """Keep permits until native work finishes, even if its request is cancelled."""
    global _shared_slots
    if settings.CPU_HEAVY_MAX_CONCURRENCY > 0 and _shared_slots is None:
        _shared_slots = asyncio.Semaphore(settings.CPU_HEAVY_MAX_CONCURRENCY)
    shared = _shared_slots if settings.CPU_HEAVY_MAX_CONCURRENCY > 0 else None

    await slots.acquire()
    try:
        if shared is not None:
            await shared.acquire()
    except asyncio.CancelledError:
        slots.release()
        raise

    def release(future: asyncio.Future) -> None:
        slots.release()
        if shared is not None:
            shared.release()
        if not future.cancelled():
            future.exception()  # Observe errors even when the original caller has left.

    loop = asyncio.get_running_loop()
    try:
        future = loop.run_in_executor(None, partial(work, *args))
    except RuntimeError:
        slots.release()
        if shared is not None:
            shared.release()
        raise
    future.add_done_callback(release)
    return await asyncio.shield(future)
