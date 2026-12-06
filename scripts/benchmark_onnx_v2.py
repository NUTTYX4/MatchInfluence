#!/usr/bin/env python3
"""
CP-14A — Isolated Linux Docker ONNX Runtime Benchmark.

Compares:
  1. PyTorch FP32 (sentence-transformers/all-MiniLM-L6-v2) inside the existing
     MatchInfluence Linux production image (`matchinfluence:cp11-local`)
  2. ONNX Runtime FP32 (exported from the exact same pinned Hugging Face revision)
  3. ONNX Runtime INT8 (dynamic QInt8 quantization of the exported FP32 ONNX graph)

All inference runs occur inside isolated Linux Docker containers (`--cpus=1`),
measuring cold-start latency, warm single-query latency (p50/p95), batch-32
latency, 4-thread concurrent inference latency, process peak RSS (`VmHWM`),
full container peak memory (`/sys/fs/cgroup/memory.peak`), Docker image size,
cosine similarity correlation against PyTorch FP32, and top-10 neighbor overlap.

Outputs structured JSON evidence to `docs/evidence/v2/onnx_benchmark.json`.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "evidence" / "v2" / "onnx_benchmark.json"
PINNED_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
PINNED_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
PYTORCH_IMAGE = "matchinfluence:cp11-local"
ONNX_IMAGE = "matchinfluence-onnx-bench:cp14a"
DOCKER_CONTEXT = "desktop-linux"


def _find_local_hf_snapshot(revision: str) -> Path | None:
    candidates = [
        Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / revision,
        Path(os.environ.get("HF_HOME", "")) / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / revision,
    ]
    for path in candidates:
        if path.is_dir() and (path / "model.safetensors").is_file():
            return path
    return None


def _build_corpus() -> tuple[list[str], list[str]]:
    """Deterministic 20 queries + 44 creator documents (64 texts total)."""
    queries = [
        "sustainable skincare serum launch with dermatologists in Bengaluru",
        "specialty coffee beans pour-over brewing guide for home baristas",
        "budget noise cancelling headphones review for remote software engineers",
        "vegan high protein meal prep recipes for busy working professionals",
        "minimalist home office desk setup and ergonomic chair recommendations",
        "electric scooter city commute range test and charging tips",
        "handloom cotton saree styling for summer weddings in South India",
        "beginner marathon training shoes and half marathon pacing plan",
        "personal finance SIP mutual funds and tax saving guide for young earners",
        "pet nutrition dry kibble and grooming essentials for golden retrievers",
        "organic cold pressed coconut oil hair care routine",
        "compact mirrorless camera lens guide for street photography",
        "indoor air purifying plants care tips for small apartments",
        "smartwatch sleep tracking accuracy and recovery metrics review",
        "artisan sourdough bread baking starter troubleshooting at home",
        "kids STEM robotics kit unboxing and weekend science projects",
        "zero waste kitchen storage jars and plastic free grocery swaps",
        "mountain biking trail gear hydration packs and helmet safety",
        "ayurvedic herbal tea blends for evening relaxation and digestion",
        "multilingual travel vlog Bengaluru Mysuru heritage food walk",
    ]
    profiles = [
        "Board certified dermatologist sharing evidence based skincare, niacinamide serums, sunscreen tests, and acne routines in Bengaluru.",
        "Specialty coffee roaster and barista teaching V60 pour-over ratios, grinder calibration, and single-origin bean tasting notes.",
        "Tech reviewer testing ANC headphones, mechanical keyboards, monitors, and ergonomic WFH desk setups for developers.",
        "Plant-based nutritionist creating 30-minute high-protein vegan lunches, tofu bowls, and macro-friendly meal prep videos.",
        "Interior designer curating minimalist study rooms, standing desks, cable management, and warm task lighting.",
        "EV mobility journalist reviewing electric scooters, real-world city range tests, battery swaps, and urban charging networks.",
        "South Indian textile stylist showcasing Kanchipuram silk, handloom cotton sarees, sustainable weavers, and festive draping.",
        "Distance runner and coach covering carbon-plate running shoes, marathon fueling, cadence drills, and injury prevention.",
        "SEBI-registered financial educator simplifying index funds, SIP compounding, term insurance, and Indian income tax slabs.",
        "Veterinary nutritionist and dog trainer reviewing puppy kibble ingredients, coat grooming tools, and positive reinforcement.",
        "Clean beauty creator focusing on scalp health, cold-pressed hair oils, sulfate-free shampoos, and curly hair methods.",
        "Street photographer reviewing Fujifilm and Sony mirrorless bodies, 35mm prime lenses, and low-light Lightroom workflows.",
        "Urban gardener teaching pothos propagation, balcony herb boxes, potting mix recipes, and low-light indoor plant care.",
        "Wearable tech analyst benchmarking GPS watches, HRV recovery rings, sleep stages, and optical heart-rate sensors.",
        "Home baker documenting wild yeast sourdough starters, hydration percentages, Dutch oven scoring, and artisan loaves.",
        "Physics teacher and maker building Arduino robots, solar cars, and hands-on STEM science experiments for children.",
        "Zero-waste homemaker sharing glass pantry organization, composting bins, beeswax wraps, and bulk store shopping habits.",
        "Enduro mountain biker reviewing trail helmets, tubeless tire sealants, suspension tuning, and Western Ghats singletrack.",
        "Holistic wellness writer exploring herbal infusions, chamomile tulsi blends, mindful breathing, and evening wind-down rituals.",
        "Bengaluru food and heritage vlogger covering Mysuru masala dosa trails, filter coffee stalls, and Kannada street food culture.",
        "ಬೆಂಗಳೂರು ಫುಡ್ ವ್ಲಾಗರ್ ಮತ್ತು ಟ್ರಾವೆಲ್ ಕ್ರಿಯೇಟರ್ — ಮೈಸೂರು ಸಾಂಪ್ರದಾಯಿಕ ತಿಂಡಿ, ಫಿಲ್ಟರ್ ಕಾಫಿ ಮತ್ತು ಕರ್ನಾಟಕ ಪ್ರವಾಸ.",
        "हिंदी और इंग्लिश टेक रिव्यूअर — बजट ईयरबड्स, स्मार्टफोन कैमरा टेस्ट और वर्क फ्रॉम होम गैजेट्स.",
        "Luxury bridal makeup artist specializing in HD airbrush glam, bold lipstick swatches, and celebrity red carpet looks.",
        "Crypto day trader discussing Bitcoin leverage, altcoin charts, NFT drops, and decentralized finance yields.",
        "Gaming streamer playing Valorant tournaments, custom RGB PC water-cooling builds, and esports mouse latency tests.",
        "Automotive restorer rebuilding vintage 1970s diesel jeeps, engine swaps, and off-road mud rally modifications.",
        "Fast-fashion haul creator reviewing under-500 rupee party dresses, trendy accessories, and college outfit lookbooks.",
        "Comedy sketch creator making relatable corporate office satire, boss parodies, and Monday morning reels.",
        "Real estate broker touring luxury penthouses, gated villa communities, and commercial property investment yields.",
        "Stand-up comedian posting crowd work clips, city tour dates, and observational humor podcasts.",
        "Astrophotographer capturing deep-sky nebulae with equatorial mounts, narrowband filters, and stacking software.",
        "Classical Carnatic violinist performing sabha concerts, raga breakdowns, and practice techniques for students.",
        "Indie game developer sharing Unity shader tutorials, pixel art animation, and Steam launch postmortems.",
        "Scuba diving instructor filming coral reef conservation, buoyancy control tips, and Andaman dive sites.",
        "Woodworking craftsman building walnut dining tables, mortise and tenon joinery, and hand-plane restoration.",
        "Parenting vlogger sharing toddler sleep schedules, baby-led weaning purees, and stroller travel reviews.",
        "CrossFit athlete demonstrating Olympic weightlifting form, kettlebell conditioning, and whey protein shakes.",
        "Bakery cafe owner filming croissant lamination, espresso latte art, and small business kitchen operations.",
        "Travel photographer documenting Himalayan treks, lightweight camping tents, and high-altitude packing lists.",
        "Bookstagram reviewer summarizing literary fiction, sci-fi trilogies, and independent bookstore hauls.",
        "Minimalist wardrobe curator building 30-piece capsule closets with linen trousers and neutral basics.",
        "DIY home renovator painting kitchen cabinets, laying peel-and-stick tiles, and budget bathroom makeovers.",
        "Sparse creator bio. Lifestyle and daily updates.",
        "Digital creator. DM for collaborations.",
    ]
    return queries, profiles


EXPORT_SCRIPT = r'''
import json
import os
from pathlib import Path
import torch
from transformers import AutoModel, AutoTokenizer
from onnxruntime.quantization import quantize_dynamic, QuantType

model_dir = Path("/model_src")
out_dir = Path("/export_out")
out_dir.mkdir(parents=True, exist_ok=True)

tokenizer = AutoTokenizer.from_pretrained(str(model_dir), local_files_only=True)
model = AutoModel.from_pretrained(str(model_dir), local_files_only=True)
model.eval()

class _OnnxWrapper(torch.nn.Module):
    def __init__(self, inner):
        super().__init__()
        self.inner = inner

    def forward(self, input_ids, attention_mask, token_type_ids):
        return self.inner(
            input_ids=input_ids,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids,
            return_dict=True,
        ).last_hidden_state

wrapped = _OnnxWrapper(model)
wrapped.eval()

dummy = tokenizer(
    ["benchmark sample text for onnx export"],
    padding=True,
    truncation=True,
    max_length=256,
    return_tensors="pt",
)

fp32_path = out_dir / "model_fp32.onnx"
int8_path = out_dir / "model_int8.onnx"

input_names = ["input_ids", "attention_mask", "token_type_ids"]
inputs = (dummy["input_ids"], dummy["attention_mask"], dummy["token_type_ids"])
dynamic_axes = {
    "input_ids": {0: "batch_size", 1: "sequence_length"},
    "attention_mask": {0: "batch_size", 1: "sequence_length"},
    "token_type_ids": {0: "batch_size", 1: "sequence_length"},
    "last_hidden_state": {0: "batch_size", 1: "sequence_length"},
}

with torch.no_grad():
    torch.onnx.export(
        wrapped,
        inputs,
        str(fp32_path),
        input_names=input_names,
        output_names=["last_hidden_state"],
        dynamic_axes=dynamic_axes,
        opset_version=14,
        do_constant_folding=True,
    )

quantize_dynamic(
    model_input=str(fp32_path),
    model_output=str(int8_path),
    weight_type=QuantType.QInt8,
)

# Copy tokenizer.json and config metadata
for fname in ["tokenizer.json", "tokenizer_config.json", "vocab.txt", "special_tokens_map.json", "config.json"]:
    src = model_dir / fname
    if src.exists():
        (out_dir / fname).write_bytes(src.read_bytes())

meta = {
    "fp32_size_bytes": fp32_path.stat().st_size,
    "int8_size_bytes": int8_path.stat().st_size,
    "opset_version": 14,
    "quantization": "onnxruntime.quantization.quantize_dynamic(QuantType.QInt8)",
}
(out_dir / "export_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
print("EXPORT_OK", json.dumps(meta))
'''


WORKER_SCRIPT = r'''
import concurrent.futures
import json
import os
import statistics
import sys
import time
from pathlib import Path
import numpy as np

T0 = time.perf_counter()

MODE = sys.argv[1]  # pytorch_fp32 | onnx_fp32 | onnx_int8
CORPUS_PATH = Path(sys.argv[2])
OUT_DIR = Path(sys.argv[3])
MODEL_DIR = Path(sys.argv[4])

corpus_data = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
all_texts = corpus_data["queries"] + corpus_data["profiles"]
queries = corpus_data["queries"]

def read_mem_metrics():
    vm_hwm_kb = None
    vm_rss_kb = None
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmHWM:"):
                vm_hwm_kb = int(line.split()[1])
            elif line.startswith("VmRSS:"):
                vm_rss_kb = int(line.split()[1])
    except Exception:
        pass
    cgroup_peak_bytes = None
    for cg_path in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        p = Path(cg_path)
        if p.exists():
            try:
                cgroup_peak_bytes = int(p.read_text(encoding="utf-8").strip())
                break
            except Exception:
                pass
    return {
        "process_vmhwm_mib": round(vm_hwm_kb / 1024.0, 2) if vm_hwm_kb is not None else None,
        "process_rss_mib": round(vm_rss_kb / 1024.0, 2) if vm_rss_kb is not None else None,
        "cgroup_memory_peak_mib": round(cgroup_peak_bytes / (1024.0 * 1024.0), 2) if cgroup_peak_bytes is not None else None,
    }

if MODE == "pytorch_fp32":
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(str(MODEL_DIR), device="cpu")

    def encode_texts(texts):
        arr = model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(arr, dtype=np.float32)

elif MODE in ("onnx_fp32", "onnx_int8"):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

    model_file = "model_fp32.onnx" if MODE == "onnx_fp32" else "model_int8.onnx"
    sess_opts = ort.SessionOptions()
    sess_opts.intra_op_num_threads = 1
    sess_opts.inter_op_num_threads = 1
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    session = ort.InferenceSession(
        str(MODEL_DIR / model_file),
        sess_options=sess_opts,
        providers=["CPUExecutionProvider"],
    )

    def encode_texts(texts):
        encs = tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        token_type_ids = np.array([e.type_ids for e in encs], dtype=np.int64)
        outputs = session.run(
            ["last_hidden_state"],
            {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_type_ids": token_type_ids,
            },
        )
        token_embeddings = outputs[0]  # (B, L, 384)
        mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
        sum_embeddings = np.sum(token_embeddings * mask_expanded, axis=1)
        sum_mask = np.clip(mask_expanded.sum(axis=1), a_min=1e-9, a_max=None)
        pooled = sum_embeddings / sum_mask
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        norms = np.clip(norms, a_min=1e-12, a_max=None)
        return (pooled / norms).astype(np.float32)
else:
    raise ValueError(f"Unknown mode: {MODE}")

# Cold-start: process startup -> first embedding finished
_ = encode_texts([queries[0]])
cold_start_ms = (time.perf_counter() - T0) * 1000.0

# Encode full 64-text corpus for exact quality comparison
corpus_embeddings = encode_texts(all_texts)
np.save(str(OUT_DIR / f"embeddings_{MODE}.npy"), corpus_embeddings)

# Warm single-query latency (30 runs)
single_latencies = []
for i in range(30):
    t_s = time.perf_counter()
    _ = encode_texts([queries[i % len(queries)]])
    single_latencies.append((time.perf_counter() - t_s) * 1000.0)
single_latencies.sort()

# Warm batch-32 latency (5 runs, take median)
batch32_texts = all_texts[:32]
batch_latencies = []
for _ in range(5):
    t_b = time.perf_counter()
    _ = encode_texts(batch32_texts)
    batch_latencies.append((time.perf_counter() - t_b) * 1000.0)

# Concurrent inference: 4 worker threads, 5 single queries each = 20 queries
def _worker_task(worker_idx):
    lats = []
    for k in range(5):
        t_c = time.perf_counter()
        _ = encode_texts([queries[(worker_idx * 5 + k) % len(queries)]])
        lats.append((time.perf_counter() - t_c) * 1000.0)
    return lats

t_conc_start = time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    futs = [pool.submit(_worker_task, idx) for idx in range(4)]
    conc_lats = [lat for f in futs for lat in f.result()]
conc_total_ms = (time.perf_counter() - t_conc_start) * 1000.0
conc_lats.sort()

mem = read_mem_metrics()

result = {
    "mode": MODE,
    "embedding_shape": list(corpus_embeddings.shape),
    "cold_start_ms": round(cold_start_ms, 2),
    "warm_single_mean_ms": round(statistics.mean(single_latencies), 2),
    "warm_single_p50_ms": round(single_latencies[len(single_latencies) // 2], 2),
    "warm_single_p95_ms": round(single_latencies[min(len(single_latencies) - 1, int(len(single_latencies) * 0.95))], 2),
    "warm_batch32_median_ms": round(statistics.median(batch_latencies), 2),
    "concurrent_4x_total_ms": round(conc_total_ms, 2),
    "concurrent_4x_p95_ms": round(conc_lats[min(len(conc_lats) - 1, int(len(conc_lats) * 0.95))], 2),
    **mem,
}
(OUT_DIR / f"result_{MODE}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"BENCH_OK {MODE}:", json.dumps(result))
'''


ONNX_DOCKERFILE = r'''
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/* && \
    pip3 install --no-cache-dir onnxruntime==1.22.0 tokenizers==0.21.1 numpy==1.26.4

WORKDIR /bench
COPY model_fp32.onnx model_int8.onnx tokenizer.json tokenizer_config.json vocab.txt special_tokens_map.json config.json /model/
COPY worker.py /bench/worker.py
'''


ONNX_INT8_ONLY_DOCKERFILE = r'''
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/* && \
    pip3 install --no-cache-dir onnxruntime==1.22.0 tokenizers==0.21.1 numpy==1.26.4

WORKDIR /bench
COPY model_int8.onnx tokenizer.json tokenizer_config.json vocab.txt special_tokens_map.json config.json /model/
COPY worker.py /bench/worker.py
'''


def _run_docker(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "--context", DOCKER_CONTEXT, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Docker command failed (exit={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def _image_size_mib(image_name: str) -> float:
    proc = _run_docker(["image", "inspect", image_name, "--format", "{{.Size}}"])
    return round(int(proc.stdout.strip()) / (1024.0 * 1024.0), 2)


def _pearson(a: np.ndarray, b: np.ndarray) -> float:
    a_c = a - a.mean()
    b_c = b - b.mean()
    denom = float(np.linalg.norm(a_c) * np.linalg.norm(b_c))
    if denom < 1e-12:
        return 0.0
    return float(np.dot(a_c, b_c) / denom)


def _rankdata(x: np.ndarray) -> np.ndarray:
    order = np.argsort(x)
    ranks = np.empty_like(order, dtype=np.float64)
    ranks[order] = np.arange(len(x), dtype=np.float64)
    return ranks


def _compare_embeddings(ref: np.ndarray, cand: np.ndarray, n_queries: int) -> dict[str, Any]:
    # Direct cosine similarity between same-text embeddings (both L2-normalized)
    direct_cos = np.sum(ref * cand, axis=1)

    # All-pairs cosine similarity matrix upper triangle
    ref_sim = ref @ ref.T
    cand_sim = cand @ cand.T
    iu = np.triu_indices(ref.shape[0], k=1)
    ref_pairs = ref_sim[iu]
    cand_pairs = cand_sim[iu]
    pearson_r = _pearson(ref_pairs, cand_pairs)
    spearman_rho = _pearson(_rankdata(ref_pairs), _rankdata(cand_pairs))

    # Top-10 nearest neighbor overlap across queries -> profiles
    ref_q = ref[:n_queries]
    ref_p = ref[n_queries:]
    cand_q = cand[:n_queries]
    cand_p = cand[n_queries:]

    ref_scores = ref_q @ ref_p.T
    cand_scores = cand_q @ cand_p.T

    top10_overlaps = []
    top1_matches = 0
    for qi in range(n_queries):
        ref_top10 = np.argsort(-ref_scores[qi])[:10]
        cand_top10 = np.argsort(-cand_scores[qi])[:10]
        overlap = len(set(ref_top10.tolist()) & set(cand_top10.tolist())) / 10.0
        top10_overlaps.append(overlap)
        if int(ref_top10[0]) == int(cand_top10[0]):
            top1_matches += 1

    return {
        "direct_cosine_mean": round(float(np.mean(direct_cos)), 6),
        "direct_cosine_min": round(float(np.min(direct_cos)), 6),
        "direct_cosine_p05": round(float(np.percentile(direct_cos, 5)), 6),
        "pairwise_pearson_r": round(pearson_r, 6),
        "pairwise_spearman_rho": round(spearman_rho, 6),
        "top10_neighbor_overlap_mean": round(float(np.mean(top10_overlaps)), 4),
        "top10_neighbor_overlap_min": round(float(np.min(top10_overlaps)), 4),
        "top1_exact_match_rate": round(top1_matches / n_queries, 4),
        "passes_0_98_correlation_gate": bool(pearson_r >= 0.98 and float(np.mean(direct_cos)) >= 0.98),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-14A Linux Docker ONNX Runtime Benchmark")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model-dir", type=Path, default=None)
    args = parser.parse_args()

    model_dir = args.model_dir or _find_local_hf_snapshot(PINNED_REVISION)
    if model_dir is None or not model_dir.is_dir():
        print(f"ERROR: Could not locate pinned model snapshot {PINNED_REVISION}", file=sys.stderr)
        return 1

    queries, profiles = _build_corpus()
    corpus_payload = {"queries": queries, "profiles": profiles}

    with tempfile.TemporaryDirectory(prefix="mi_cp14a_") as tmp_str:
        tmp = Path(tmp_str)
        export_dir = tmp / "export"
        out_dir = tmp / "out"
        export_dir.mkdir()
        out_dir.mkdir()

        (tmp / "corpus.json").write_text(json.dumps(corpus_payload, ensure_ascii=False), encoding="utf-8")
        (tmp / "export_onnx.py").write_text(EXPORT_SCRIPT, encoding="utf-8")
        (tmp / "worker.py").write_text(WORKER_SCRIPT, encoding="utf-8")

        # 1. Export FP32 & INT8 ONNX models inside Linux container using the exact pinned PyTorch stack
        print("[1/5] Exporting FP32 and INT8 ONNX models inside Linux Docker...")
        export_cmd = [
            "run", "--rm", "--user", "root",
            "-v", f"{model_dir}:/model_src:ro",
            "-v", f"{export_dir}:/export_out",
            "-v", f"{tmp / 'export_onnx.py'}:/tmp/export_onnx.py:ro",
            PYTORCH_IMAGE,
            "bash", "-lc",
            "pip install --no-cache-dir -q onnx==1.17.0 onnxruntime==1.22.0 && python /tmp/export_onnx.py",
        ]
        exp_proc = _run_docker(export_cmd)
        print(exp_proc.stdout.strip())
        export_meta = json.loads((export_dir / "export_meta.json").read_text(encoding="utf-8"))

        # 2. Build clean minimal ONNX Linux images (FP32+INT8 benchmark image & INT8-only size check)
        print("[2/5] Building clean Linux ONNX Docker runtime images...")
        shutil.copy2(tmp / "worker.py", export_dir / "worker.py")
        (export_dir / "Dockerfile.both").write_text(ONNX_DOCKERFILE, encoding="utf-8")
        (export_dir / "Dockerfile.int8").write_text(ONNX_INT8_ONLY_DOCKERFILE, encoding="utf-8")
        _run_docker(["build", "--pull=false", "-f", str(export_dir / "Dockerfile.both"), "-t", ONNX_IMAGE, str(export_dir)])
        int8_image = "matchinfluence-onnx-int8-only:cp14a"
        _run_docker(["build", "--pull=false", "-f", str(export_dir / "Dockerfile.int8"), "-t", int8_image, str(export_dir)])

        pytorch_image_mib = _image_size_mib(PYTORCH_IMAGE)
        onnx_both_image_mib = _image_size_mib(ONNX_IMAGE)
        onnx_int8_only_image_mib = _image_size_mib(int8_image)

        # 3. Run PyTorch FP32 benchmark inside isolated Linux container
        print("[3/5] Running PyTorch FP32 benchmark in isolated Linux container...")
        # First test strict 512m limit (recording OOM if it happens), then 1536m if needed
        pt_512 = _run_docker(
            [
                "run", "--rm", "--cpus=1", "--memory=512m", "--memory-swap=512m",
                "-v", f"{model_dir}:/model:ro",
                "-v", f"{tmp / 'corpus.json'}:/bench/corpus.json:ro",
                "-v", f"{tmp / 'worker.py'}:/bench/worker.py:ro",
                "-v", f"{out_dir}:/out",
                PYTORCH_IMAGE,
                "python", "/bench/worker.py", "pytorch_fp32", "/bench/corpus.json", "/out", "/model",
            ],
            check=False,
        )
        pytorch_512m_exit_code = pt_512.returncode
        if pt_512.returncode == 0:
            print(pt_512.stdout.strip())
            pytorch_mem_limit = "512m"
        else:
            print(f"PyTorch FP32 failed at 512m (exit={pt_512.returncode}); retrying at 1536m...")
            pt_1536 = _run_docker(
                [
                    "run", "--rm", "--cpus=1", "--memory=1536m", "--memory-swap=1536m",
                    "-v", f"{model_dir}:/model:ro",
                    "-v", f"{tmp / 'corpus.json'}:/bench/corpus.json:ro",
                    "-v", f"{tmp / 'worker.py'}:/bench/worker.py:ro",
                    "-v", f"{out_dir}:/out",
                    PYTORCH_IMAGE,
                    "python", "/bench/worker.py", "pytorch_fp32", "/bench/corpus.json", "/out", "/model",
                ]
            )
            print(pt_1536.stdout.strip())
            pytorch_mem_limit = "1536m"

        # 4. Run ONNX FP32 and ONNX INT8 benchmarks inside isolated Linux container (--cpus=1 --memory=512m)
        print("[4/5] Running ONNX FP32 and ONNX INT8 benchmarks in isolated Linux containers...")
        for mode in ("onnx_fp32", "onnx_int8"):
            img = int8_image if mode == "onnx_int8" else ONNX_IMAGE
            proc = _run_docker(
                [
                    "run", "--rm", "--cpus=1", "--memory=512m", "--memory-swap=512m",
                    "-v", f"{tmp / 'corpus.json'}:/bench/corpus.json:ro",
                    "-v", f"{out_dir}:/out",
                    img,
                    "python3", "/bench/worker.py", mode, "/bench/corpus.json", "/out", "/model",
                ]
            )
            print(proc.stdout.strip())

        # 5. Aggregate metrics & quality parity
        print("[5/5] Computing cosine correlation and top-10 neighbor overlap...")
        res_pt = json.loads((out_dir / "result_pytorch_fp32.json").read_text(encoding="utf-8"))
        res_fp32 = json.loads((out_dir / "result_onnx_fp32.json").read_text(encoding="utf-8"))
        res_int8 = json.loads((out_dir / "result_onnx_int8.json").read_text(encoding="utf-8"))

        emb_pt = np.load(str(out_dir / "embeddings_pytorch_fp32.npy"))
        emb_fp32 = np.load(str(out_dir / "embeddings_onnx_fp32.npy"))
        emb_int8 = np.load(str(out_dir / "embeddings_onnx_int8.npy"))

        parity_fp32 = _compare_embeddings(emb_pt, emb_fp32, len(queries))
        parity_int8 = _compare_embeddings(emb_pt, emb_int8, len(queries))

        # Clean up temporary benchmark images
        _run_docker(["rmi", "-f", ONNX_IMAGE, int8_image], check=False)

        payload = {
            "benchmark_version": "cp14a-v1",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "environment": {
                "docker_context": DOCKER_CONTEXT,
                "cpu_limit": "1 vCPU (--cpus=1)",
                "onnx_memory_limit": "512m (--memory=512m --memory-swap=512m)",
                "pytorch_512m_exit_code": pytorch_512m_exit_code,
                "pytorch_measured_memory_limit": pytorch_mem_limit,
            },
            "model": {
                "model_id": PINNED_MODEL_ID,
                "pinned_revision": PINNED_REVISION,
                "pooling": "mean_pooling_with_attention_mask",
                "normalization": "l2_unit_norm",
                "max_sequence_length": 256,
                "corpus_size": len(queries) + len(profiles),
                "query_count": len(queries),
                "profile_count": len(profiles),
                "export_metadata": {
                    "fp32_onnx_mib": round(export_meta["fp32_size_bytes"] / (1024.0 * 1024.0), 2),
                    "int8_onnx_mib": round(export_meta["int8_size_bytes"] / (1024.0 * 1024.0), 2),
                    "opset_version": export_meta["opset_version"],
                    "quantization": export_meta["quantization"],
                },
            },
            "docker_image_sizes_mib": {
                "pytorch_fp32_production_image": pytorch_image_mib,
                "onnx_runtime_both_models_image": onnx_both_image_mib,
                "onnx_runtime_int8_only_image": onnx_int8_only_image_mib,
                "int8_vs_pytorch_reduction_pct": round((1.0 - onnx_int8_only_image_mib / pytorch_image_mib) * 100.0, 2),
            },
            "runtimes": {
                "pytorch_fp32": {
                    **res_pt,
                    "meets_300mib_container_peak_target": bool(
                        res_pt.get("cgroup_memory_peak_mib") is not None and res_pt["cgroup_memory_peak_mib"] <= 300.0
                    ),
                },
                "onnx_fp32": {
                    **res_fp32,
                    "quality_vs_pytorch_fp32": parity_fp32,
                    "meets_300mib_container_peak_target": bool(
                        res_fp32.get("cgroup_memory_peak_mib") is not None and res_fp32["cgroup_memory_peak_mib"] <= 300.0
                    ),
                },
                "onnx_int8": {
                    **res_int8,
                    "quality_vs_pytorch_fp32": parity_int8,
                    "meets_300mib_container_peak_target": bool(
                        res_int8.get("cgroup_memory_peak_mib") is not None and res_int8["cgroup_memory_peak_mib"] <= 300.0
                    ),
                },
            },
        }

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote CP-14A evidence to {args.output}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
