# MatchInfluence V2 — Linux Docker ONNX Runtime Benchmark (`CP-14A`)

**Checkpoint:** `CP-14A`  
**Branch:** `production/frontend-experience`  
**Evidence:** [`docs/evidence/v2/onnx_benchmark.json`](evidence/v2/onnx_benchmark.json)  
**Benchmark Script:** [`scripts/benchmark_onnx_v2.py`](../scripts/benchmark_onnx_v2.py)

---

## 1. Test Methodology & Reproducibility

All three embedding runtimes were benchmarked inside isolated Linux Docker containers (`--cpus=1`, `--memory=512m --memory-swap=512m`) on the exact same pinned Hugging Face model revision:

- **Model:** `sentence-transformers/all-MiniLM-L6-v2`
- **Pinned Revision:** `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- **Export:** PyTorch `torch.onnx.export` (`opset_version=14`, constant folding) -> `model_fp32.onnx` (`86.23 MiB`); dynamic quantization via `onnxruntime.quantization.quantize_dynamic(QuantType.QInt8)` -> `model_int8.onnx` (`21.86 MiB`).
- **Tokenization / Pooling / Normalization:** Identical `tokenizer.json` (`max_length=256`), attention-masked mean pooling, L2 unit normalization (`384`-dim `float32`).
- **Corpus:** `64` texts (`20` campaign queries + `44` creator profiles including English, Kannada, Hindi, sparse, and hard-negative bios).

---

## 2. Measured Container, Latency & Memory Results

| Metric | PyTorch FP32 (`matchinfluence:cp11-local`) | ONNX Runtime FP32 | ONNX Runtime INT8 |
| --- | ---: | ---: | ---: |
| Docker Image Size | 2,393.90 MiB | 669.12 MiB (both models) | **503.93 MiB** (-78.95%) |
| Cold-Start Time | 7,180.29 ms | **165.06 ms** (43.5x faster) | **117.06 ms** (61.3x faster) |
| Warm Single Query (p50) | 97.02 ms | **4.95 ms** (19.6x faster) | **2.05 ms** (47.3x faster) |
| Warm Single Query (p95) | 98.82 ms | **5.54 ms** | **2.74 ms** |
| Warm Batch-32 (median) | 998.50 ms | **200.75 ms** | **84.31 ms** |
| Concurrent 4x Threads (total) | 910.03 ms | **104.32 ms** | **13.43 ms** |
| Process Peak RSS (`VmHWM`) | 549.85 MiB | 272.23 MiB | 179.84 MiB |
| **Full Container Peak Memory (`/sys/fs/cgroup/memory.peak`)** | **478.45 MiB** (FAIL > 300) | **251.24 MiB** (**PASS <= 300**) | **147.18 MiB** (**PASS <= 300**) |

---

## 3. Quality Parity vs. PyTorch FP32 (`>= 0.98` Correlation Gate)

| Quality Metric | ONNX Runtime FP32 | ONNX Runtime INT8 (Dynamic QInt8) |
| --- | ---: | ---: |
| Direct Cosine Similarity (mean / min) | **1.000000 / 1.000000** | 0.960487 / 0.870307 |
| Pairwise Cosine Pearson `r` | **1.000000** | 0.968677 |
| Pairwise Cosine Spearman `rho` | **1.000000** | 0.957464 |
| Top-10 Neighbor Overlap (mean / min) | **1.0000 / 1.0000** | 0.8500 / 0.7000 |
| Top-1 Exact Match Rate | **1.0000** | 0.9500 |
| **Passes `>= 0.98` Correlation Gate?** | **YES (EXACT PARITY)** | **NO (FAILS GATE)** |

---

## 4. Engineering Decision

1. **ONNX Runtime FP32 is the verified, recommended runtime** for lightweight production migration:
   - Achieves **exact `1.000000` cosine and top-10 neighbor parity** with PyTorch FP32.
   - Already achieves **`251.24 MiB` full container peak memory** — comfortably meeting the experimental `<= 300 MiB` target without sacrificing a single bit of embedding quality.
   - Delivers **43.5x faster cold start** (`165.06 ms` vs `7,180.29 ms`) and **19.6x faster warm single-query latency** (`4.95 ms` vs `97.02 ms`).
2. **Naive dynamic INT8 quantization (`quantize_dynamic`) is REJECTED for production** at this checkpoint because its pairwise cosine Pearson correlation (`0.9687`) and top-10 neighbor overlap (`0.8500`) fail the mandatory `>= 0.98` quality gate. Future INT8 adoption would require selective layer exclusion or static calibration re-benchmarking.
3. **Production Runtime Unchanged in This Checkpoint:** Existing PyTorch `sentence-transformers` remains untouched in `requirements.txt` and `Dockerfile` until a dedicated runtime cutover checkpoint is approved.
