# MatchInfluence V2 — ONNX FP32 FastAPI Runtime Integration (`CP-14C`)

**Branch:** `production/frontend-experience`  
**Evidence:** [`docs/evidence/v2/lightweight_app_benchmark.json`](evidence/v2/lightweight_app_benchmark.json)  
**Artifact Manifest:** [`model_artifacts/all-MiniLM-L6-v2-onnx/manifest.json`](../model_artifacts/all-MiniLM-L6-v2-onnx/manifest.json)  
**Lightweight Image:** [`Dockerfile.lightweight`](../Dockerfile.lightweight) · [`requirements-lightweight.txt`](../requirements-lightweight.txt)

---

## 1. Runtime Abstraction & Artifact Packaging

- `app/config.py` exposes `EMBEDDING_BACKEND: Literal["torch", "onnx"] = "torch"` (default `torch` for legacy rollback compatibility), `EMBEDDING_MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"`, `ONNX_MODEL_DIR`, `ONNX_MODEL_FILENAME = "model_fp32.onnx"`, and `ONNX_VERIFY_CHECKSUM = True`.
- `app/services/ai.py` provides `TorchEmbeddingRuntime` and `OnnxEmbeddingRuntime`:
  - `OnnxEmbeddingRuntime` loads strictly from local pre-packaged artifacts (**zero runtime downloads**), validates `manifest.json` pinned revision and SHA-256 checksums for `model_fp32.onnx` and `tokenizer.json`, applies `max_length=256` truncation, attention-mask mean pooling, and L2 unit normalization.
  - Model attribution and Apache-2.0 license notice are packaged in `model_artifacts/all-MiniLM-L6-v2-onnx/LICENSE_NOTICE.txt`.
- `Dockerfile.lightweight` installs only `requirements-lightweight.txt`. Verified inside the built container: `torch=false`, `sentence_transformers=false`, `transformers=false`, `chromadb=false`, `onnxruntime=true`, `tokenizers=true`.

---

## 2. Complete FastAPI Application Measurements (`--cpus=1 --memory=512m`)

Executed via `scripts/verify_lightweight_app_v2.py` against a disposable `pgvector/pgvector:0.8.1-pg16` database seeded with the `221` canonical creator records:

| Metric | Measured Value | Target / Comparison |
| --- | ---: | --- |
| Lightweight Docker Image Size | **1,072.26 MiB** | Legacy PyTorch image `2,393.90 MiB` (**-55.21%**) |
| Cold Readiness Time (`GET /health/ready`, incl. Alembic) | **2,481.26 ms** | `status="ready"`, `backend="onnx"`, `vector_backend="pgvector"` |
| Startup Memory (cgroup current / peak) | **73.36 / 73.36 MiB** | — |
| Idle Memory (cgroup current / peak) | **73.20 / 73.36 MiB** | — |
| Peak Memory During Cold + Warm `/match` | **281.07 MiB** (steady `236.44 MiB`) | **PASS** (`<= 300 MiB` target & `< 512 MiB` limit) |
| Peak Memory During 4x Concurrent `/match` | **281.07 MiB** (steady `237.26 MiB`) | **PASS** |
| Cold `/match` Endpoint Latency | **483.81 ms** | First ONNX session load + query |
| Warm `/match` Endpoint Latency (p50 / p95 / mean) | **42.25 / 47.53 / 38.24 ms** | **PASS** (`<= 250 ms` gate) |
| 4x Concurrent `/match` Total / Max Latency | **161.17 / 153.91 ms** | — |
| Container Restart Total / Ready Time | **2,341.19 / 1,360.29 ms** | Shortlist persisted across restart (`true`) |

---

## 3. Security Audit Comparison

- **Lightweight candidate (`pip-audit -r requirements-lightweight.txt --desc off`):** **`No known vulnerabilities found`** (`0` findings, `0` waivers).
- **Legacy runtime (`pip-audit -r requirements.txt`):** `0` unwaived findings (`4` documented no-upstream-fix `chromadb` server-mode waivers remain applicable wherever `requirements.txt` / ChromaDB is still deployed).
