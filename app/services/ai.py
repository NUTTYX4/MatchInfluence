"""
Embedding runtime abstraction (CP-14C).

Supports:
- EMBEDDING_BACKEND=torch (legacy CPU SentenceTransformer runtime, preserved for rollback)
- EMBEDDING_BACKEND=onnx  (lightweight ONNX Runtime FP32 + HuggingFace tokenizers, zero runtime downloads)

Pinned model revision: sentence-transformers/all-MiniLM-L6-v2 @ 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
Parity guarantees: max_length=256 truncation, attention-mask mean pooling, L2 unit normalization.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import threading
from pathlib import Path
from typing import Any, Awaitable, Callable, List, Optional, Protocol

from app.config import settings
from app.core.cpu import run_cpu_bound

logger = logging.getLogger(__name__)
EMBEDDING_NORMALIZATION_VERSION = "strip-mean-pool-l2-v1"

_runtime_lock = threading.Lock()
_runtime: Optional["EmbeddingRuntime"] = None
_runtime_backend: Optional[str] = None
_embedding_sem: Optional[asyncio.Semaphore] = None
_embedding_override: Optional[Callable[[str], Awaitable[List[float]]]] = None


def _get_embedding_sem() -> asyncio.Semaphore:
    global _embedding_sem
    if _embedding_sem is None:
        _embedding_sem = asyncio.Semaphore(max(1, settings.EMBEDDING_MAX_CONCURRENCY))
    return _embedding_sem


def set_embedding_override(fn: Optional[Callable[[str], Awaitable[List[float]]]]) -> None:
    """Allow isolated tests to supply deterministic 384-dim embeddings without loading model weights."""
    global _embedding_override
    _embedding_override = fn


def reset_embedding_runtime() -> None:
    """Reset cached runtime instance (used by tests when switching EMBEDDING_BACKEND)."""
    global _runtime, _runtime_backend
    with _runtime_lock:
        _runtime = None
        _runtime_backend = None


def validate_embedding(vector: List[float], expected_dim: Optional[int] = None) -> List[float]:
    """
    Validate embedding dimensionality, finiteness, and non-zero norm.
    Rejects empty, NaN/Inf, wrong-dimension, and zero vectors.
    """
    dim = expected_dim or settings.EMBEDDING_DIM
    if not isinstance(vector, list) or len(vector) != dim:
        raise ValueError(
            f"Invalid embedding dimension: expected {dim}, got "
            f"{len(vector) if isinstance(vector, list) else type(vector).__name__}."
        )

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


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class EmbeddingRuntime(Protocol):
    backend_name: str
    model_name: str
    model_revision: str

    def encode_sync(self, text: str) -> List[float]: ...

    def metadata(self) -> dict[str, Any]: ...


class TorchEmbeddingRuntime:
    """Legacy CPU SentenceTransformer runtime (kept for rollback compatibility)."""

    backend_name = "torch"

    def __init__(self, model_name: str, model_revision: str):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model_revision = model_revision
        logger.info("Lazily loading PyTorch embedding model '%s' (CPU)...", model_name)
        self._model = SentenceTransformer(model_name, device="cpu")
        logger.info("PyTorch embedding model '%s' loaded.", model_name)

    def encode_sync(self, text: str) -> List[float]:
        raw = self._model.encode(text, normalize_embeddings=True).tolist()
        return validate_embedding(raw)

    def metadata(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "model_name": self.model_name,
            "model_revision": self.model_revision,
            "embedding_dim": settings.EMBEDDING_DIM,
        }


class OnnxEmbeddingRuntime:
    """
    Lightweight ONNX Runtime FP32 embedding runtime (CP-14C).
    Loads strictly from pre-packaged local artifacts with SHA-256 verification.
    Never performs runtime network downloads.
    """

    backend_name = "onnx"

    def __init__(
        self,
        model_dir: Path,
        model_filename: str,
        expected_revision: str,
        verify_checksum: bool = True,
        intra_op_threads: int = 1,
        inter_op_threads: int = 1,
    ):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._np = np
        self.model_name = settings.EMBEDDING_MODEL_NAME
        self.model_revision = expected_revision
        self.model_dir = model_dir
        self.model_path = model_dir / model_filename
        self.tokenizer_path = model_dir / "tokenizer.json"
        self.manifest_path = model_dir / "manifest.json"
        self.checksum_verified = False

        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"ONNX model artifact missing at '{self.model_path}'. "
                "Runtime downloads are disabled; package artifacts with scripts/export_onnx_artifacts.py."
            )
        if not self.tokenizer_path.is_file():
            raise FileNotFoundError(f"Tokenizer artifact missing at '{self.tokenizer_path}'.")

        if verify_checksum:
            if not self.manifest_path.is_file():
                raise FileNotFoundError(
                    f"ONNX manifest.json missing at '{self.manifest_path}' while ONNX_VERIFY_CHECKSUM=True."
                )
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if manifest.get("pinned_revision") != expected_revision:
                raise ValueError(
                    f"ONNX artifact revision mismatch: manifest={manifest.get('pinned_revision')}, "
                    f"expected={expected_revision}."
                )
            checksums = manifest.get("sha256") or {}
            for fname, fpath in ((model_filename, self.model_path), ("tokenizer.json", self.tokenizer_path)):
                expected_hash = checksums.get(fname)
                if not expected_hash:
                    raise ValueError(f"Missing SHA-256 entry for '{fname}' in manifest.json.")
                actual_hash = _sha256_file(fpath)
                if actual_hash != expected_hash:
                    raise ValueError(
                        f"Checksum verification failed for '{fname}': expected {expected_hash}, got {actual_hash}."
                    )
            self.checksum_verified = True

        self._tokenizer = Tokenizer.from_file(str(self.tokenizer_path))
        self._tokenizer.enable_truncation(max_length=256)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = max(1, int(intra_op_threads))
        sess_opts.inter_op_num_threads = max(1, int(inter_op_threads))
        sess_opts.enable_cpu_mem_arena = settings.ONNX_ENABLE_CPU_MEM_ARENA
        sess_opts.enable_mem_pattern = settings.ONNX_ENABLE_CPU_MEM_ARENA
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        logger.info(
            "Loading ONNX FP32 embedding model '%s' (revision=%s, checksum_verified=%s)...",
            self.model_path.name,
            self.model_revision,
            self.checksum_verified,
        )
        self._session = ort.InferenceSession(
            str(self.model_path),
            sess_options=sess_opts,
            providers=["CPUExecutionProvider"],
        )
        # The packaged ONNX protobuf has been deserialized. Release its clean file pages so
        # they don't compete with later inference and password hashing in a small cgroup.
        if hasattr(os, "posix_fadvise"):
            try:
                with self.model_path.open("rb") as model_file:
                    os.posix_fadvise(model_file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except OSError:
                logger.debug("Unable to release ONNX model file cache", exc_info=True)
        logger.info("ONNX FP32 embedding runtime ready.")

    def encode_sync(self, text: str) -> List[float]:
        np = self._np
        enc = self._tokenizer.encode(text)
        input_ids = np.array([enc.ids], dtype=np.int64)
        attention_mask = np.array([enc.attention_mask], dtype=np.int64)
        token_type_ids = np.array([enc.type_ids], dtype=np.int64)

        outputs = self._session.run(
            ["last_hidden_state"],
            {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_type_ids": token_type_ids,
            },
        )
        token_embeddings = outputs[0]  # (1, seq_len, 384)
        mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
        sum_embeddings = np.sum(token_embeddings * mask_expanded, axis=1)
        sum_mask = np.clip(mask_expanded.sum(axis=1), a_min=1e-9, a_max=None)
        pooled = sum_embeddings / sum_mask
        norms = np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), a_min=1e-12, a_max=None)
        normalized = (pooled / norms).astype(np.float32)[0].tolist()
        return validate_embedding(normalized)

    def metadata(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "model_name": self.model_name,
            "model_revision": self.model_revision,
            "model_filename": self.model_path.name,
            "checksum_verified": self.checksum_verified,
            "embedding_dim": settings.EMBEDDING_DIM,
        }


def _get_runtime() -> EmbeddingRuntime:
    global _runtime, _runtime_backend
    desired = settings.EMBEDDING_BACKEND
    if _runtime is None or _runtime_backend != desired:
        with _runtime_lock:
            if _runtime is None or _runtime_backend != desired:
                if desired == "onnx":
                    _runtime = OnnxEmbeddingRuntime(
                        model_dir=Path(settings.ONNX_MODEL_DIR),
                        model_filename=settings.ONNX_MODEL_FILENAME,
                        expected_revision=settings.EMBEDDING_MODEL_REVISION,
                        verify_checksum=settings.ONNX_VERIFY_CHECKSUM,
                        intra_op_threads=settings.ONNX_INTRA_OP_THREADS,
                        inter_op_threads=settings.ONNX_INTER_OP_THREADS,
                    )
                else:
                    _runtime = TorchEmbeddingRuntime(
                        model_name=settings.EMBEDDING_MODEL_NAME,
                        model_revision=settings.EMBEDDING_MODEL_REVISION,
                    )
                _runtime_backend = desired
    return _runtime


def get_embedding_runtime_info() -> dict[str, Any]:
    """Return active embedding runtime status without triggering a cold load."""
    if _runtime is not None and _runtime_backend == settings.EMBEDDING_BACKEND:
        return {"loaded": True, **_runtime.metadata()}
    return {
        "loaded": False,
        "backend": settings.EMBEDDING_BACKEND,
        "model_name": settings.EMBEDDING_MODEL_NAME,
        "model_revision": settings.EMBEDDING_MODEL_REVISION,
        "embedding_dim": settings.EMBEDDING_DIM,
    }


class AIEngine:
    @staticmethod
    def _get_embedding_sync(text: str) -> List[float]:
        runtime = _get_runtime()
        return runtime.encode_sync(text)

    @staticmethod
    async def get_embedding(text: str) -> List[float]:
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            raise ValueError("Cannot generate embedding for empty text.")

        if _embedding_override is not None:
            async with _get_embedding_sem():
                vec = await _embedding_override(cleaned_text)
                return validate_embedding(vec)
        return await run_cpu_bound(_get_embedding_sem(), AIEngine._get_embedding_sync, cleaned_text)
