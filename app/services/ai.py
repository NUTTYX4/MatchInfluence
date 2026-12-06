import asyncio
import logging
import math
import threading
from typing import Awaitable, Callable, List, Optional

from app.config import settings

logger = logging.getLogger(__name__)

_model_lock = threading.Lock()
_model = None
_embedding_sem: Optional[asyncio.Semaphore] = None
_embedding_override: Optional[Callable[[str], Awaitable[List[float]]]] = None


def _get_embedding_sem() -> asyncio.Semaphore:
    global _embedding_sem
    if _embedding_sem is None:
        _embedding_sem = asyncio.Semaphore(max(1, settings.EMBEDDING_MAX_CONCURRENCY))
    return _embedding_sem


def set_embedding_override(fn: Optional[Callable[[str], Awaitable[List[float]]]]) -> None:
    """Allow isolated tests to supply deterministic 384-dim embeddings without loading torch."""
    global _embedding_override
    _embedding_override = fn


def validate_embedding(vector: List[float], expected_dim: Optional[int] = None) -> List[float]:
    """
    Validate embedding dimensionality, finiteness, and non-zero norm.
    Rejects empty, NaN/Inf, wrong-dimension, and zero vectors.
    """
    dim = expected_dim or settings.EMBEDDING_DIM
    if not isinstance(vector, list) or len(vector) != dim:
        raise ValueError(f"Invalid embedding dimension: expected {dim}, got {len(vector) if isinstance(vector, list) else type(vector).__name__}.")

    cleaned: List[float] = []
    norm_sq = 0.0
    for val in vector:
        f = float(val)
        if not math.isfinite(f):
            raise ValueError("Embedding contains non-finite (NaN or Inf) values.")
        cleaned.append(f)
        norm_sq += f * f

    if math.sqrt(norm_sq) < 1e-8:
        raise ValueError("Zero or near-zero embedding vectors are rejected.")

    return cleaned


def _get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                logger.info("Lazily loading embedding model '%s' (CPU)...", settings.EMBEDDING_MODEL_NAME)
                _model = SentenceTransformer(settings.EMBEDDING_MODEL_NAME, device="cpu")
                logger.info("Embedding model '%s' loaded.", settings.EMBEDDING_MODEL_NAME)
    return _model


class AIEngine:
    @staticmethod
    def _get_embedding_sync(text: str) -> List[float]:
        model = _get_model()
        raw = model.encode(text, normalize_embeddings=True).tolist()
        return validate_embedding(raw)

    @staticmethod
    async def get_embedding(text: str) -> List[float]:
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            raise ValueError("Cannot generate embedding for empty text.")

        async with _get_embedding_sem():
            if _embedding_override is not None:
                vec = await _embedding_override(cleaned_text)
                return validate_embedding(vec)

            return await asyncio.to_thread(AIEngine._get_embedding_sync, cleaned_text)
