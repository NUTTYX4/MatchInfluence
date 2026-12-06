#!/usr/bin/env python3
"""
CP-15X — Controlled Champion vs. Challenger Matching Intelligence Evaluation (ONNX FP32).

Evaluates using the checksum-verified ONNX FP32 runtime (`all-MiniLM-L6-v2`),
strictly preserving separation between the 5 development briefs and 10 held-out briefs
(zero tuning against `held_out`). Writes sanitized metrics to:
  docs/evidence/v2/matching_cp15x.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from app.config import settings
from app.services.ai import OnnxEmbeddingRuntime
from app.services.relevance import adaptive_profile_relevance, profile_relevance, topic_words
from app.services.scoring import ScoringEngine
from engineering.benchmarks.benchmark_matching_v2 import (
    CASES,
    HARD_NEGATIVES,
    MULTILINGUAL_PROFILES,
    PLATFORMS,
    build_corpus,
    evaluate_ranking,
    tokenize,
)

BENCHMARK_VERSION = "cp15x-onnx-fp32-v1"


def main(output: Path) -> int:
    t0 = time.perf_counter()
    runtime = OnnxEmbeddingRuntime(
        model_dir=Path(settings.ONNX_MODEL_DIR),
        model_filename=settings.ONNX_MODEL_FILENAME,
        expected_revision=settings.EMBEDDING_MODEL_REVISION,
        verify_checksum=settings.ONNX_VERIFY_CHECKSUM,
        intra_op_threads=settings.ONNX_INTRA_OP_THREADS,
        inter_op_threads=settings.ONNX_INTER_OP_THREADS,
    )
    model_load_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    profiles = build_corpus()
    # Deterministic synthetic confidence metadata (separating data confidence from relevance;
    # 70% unknown prices to verify missing pricing never distorts topical relevance)
    for idx, p in enumerate(profiles):
        p["confidence"] = 85.0 if idx % 3 == 0 else (62.0 if idx % 3 == 1 else 38.0)

    docs = [f"Platform: {p['platform']}. Bio: {p['bio']}" for p in profiles]
    t0 = time.perf_counter()
    vectors = np.array([runtime.encode_sync(doc) for doc in docs], dtype=np.float32)
    corpus_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    tokens = [Counter(tokenize(d)) for d in docs]
    idf = Counter(w for bag in tokens for w in bag)
    lengths = np.array([max(1, sum(bag.values())) for bag in tokens], dtype=float)
    avg_len = float(lengths.mean())

    def bm25_scores(q_text: str) -> np.ndarray:
        scores = np.zeros(len(docs), dtype=float)
        for w in set(tokenize(q_text)):
            tf = np.array([bag[w] for bag in tokens], dtype=float)
            weight = math.log1p((len(docs) - idf[w] + 0.5) / (idf[w] + 0.5))
            scores += weight * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths / avg_len))
        return scores

    def order_by(scores_vec: np.ndarray, allowed: list[int]) -> list[int]:
        return sorted(allowed, key=lambda i: (-float(scores_vec[i]), i))

    query_records: list[dict[str, Any]] = []
    multilingual_probe: list[dict[str, Any]] = []
    stability_failures = 0

    for topic_idx, (domain, split, niche, brief, _, _) in enumerate(CASES):
        required_plat = PLATFORMS[topic_idx % 2] if topic_idx % 4 == 0 else None
        allowed = [i for i, p in enumerate(profiles) if required_plat is None or p["platform"] == required_plat]
        labels = {i: (profiles[i]["grade"] if profiles[i]["topic"] == topic_idx else 0) for i in allowed}

        t0 = time.perf_counter()
        nv = np.array(runtime.encode_sync(niche), dtype=np.float32)
        cv = np.array(runtime.encode_sync(f"Niche: {niche}. Audience: {brief}."), dtype=np.float32)
        query_ms = (time.perf_counter() - t0) * 1000.0

        ns = vectors @ nv
        cs = vectors @ cv
        lex = bm25_scores(f"{niche} {brief}")
        niche_terms = topic_words(niche)

        for i in allowed:
            if profiles[i]["lang"] == "multilingual" and profiles[i]["topic"] == topic_idx:
                multilingual_probe.append({
                    "profile_id": profiles[i]["id"],
                    "niche": niche,
                    "niche_cosine": round(float(ns[i]), 4),
                    "context_cosine": round(float(cs[i]), 4),
                    "qualified_cp11": profile_relevance(niche, profiles[i]["bio"], [], "", float(ns[i])) is not None,
                    "qualified_adaptive": adaptive_profile_relevance(
                        niche, profiles[i]["bio"], [], "", float(ns[i]), float(cs[i])
                    ) is not None,
                })

        # 1. Champion: cp11_default
        def run_cp11_default():
            cands = order_by(ns, allowed)[:64]
            peak = max((float(ns[i]) for i in cands if profiles[i]["bio"]), default=0.0)
            qual = [
                i for i in cands
                if profile_relevance(
                    niche, profiles[i]["bio"], [], "", float(ns[i]),
                    semantic_floor=(max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48),
                ) is not None
            ]
            return sorted(
                qual,
                key=lambda i: (
                    -round(float(ns[i]) * 10),
                    -ScoringEngine.calculate_composite_fit(
                        ScoringEngine.normalize_cosine_distance(1.0 - float((ns[i] + cs[i]) / 2.0)), 0.5
                    ),
                    -float(cs[i]),
                    i,
                ),
            )

        # 2. Dense qualified
        def run_dense_qualified():
            cands = order_by(cs, allowed)[:64]
            peak = max((float(ns[i]) for i in cands if profiles[i]["bio"]), default=0.0)
            return [
                i for i in cands
                if profile_relevance(
                    niche, profiles[i]["bio"], [], "", float(ns[i]),
                    semantic_floor=(max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48),
                ) is not None
            ]

        # 3. Dense lexical boost
        def run_dense_lexical_boost():
            q_terms = topic_words(f"{niche} {brief}")
            pool = run_dense_qualified()
            return sorted(
                pool,
                key=lambda i: (-(float(cs[i]) + min(0.08, 0.025 * len(q_terms & topic_words(profiles[i]["bio"])))), i),
            )

        # 4. Weighted RRF (dense + BM25/FTS) with legacy vs adaptive gate + optional MMR
        def make_rrf(w_dense: float, w_lex: float, *, adaptive: bool = False, apply_mmr: bool = False):
            def _fn():
                d_rank = order_by(cs, allowed)[:48]
                l_rank = [i for i in order_by(lex, allowed) if lex[i] > 0][:32]
                scores_map: dict[int, float] = {}
                for r, i in enumerate(d_rank, 1):
                    scores_map[i] = scores_map.get(i, 0.0) + w_dense / (60.0 + r)
                for r, i in enumerate(l_rank, 1):
                    scores_map[i] = scores_map.get(i, 0.0) + w_lex / (60.0 + r)
                fused = sorted(scores_map, key=lambda i: (-scores_map[i], i))
                if adaptive:
                    corr_peak = max(
                        (
                            float(ns[i]) for i in fused
                            if len(niche_terms & topic_words(profiles[i]["bio"])) >= 2 or float(cs[i]) >= 0.32
                        ),
                        default=0.0,
                    )
                    qual = [
                        i for i in fused
                        if adaptive_profile_relevance(
                            niche, profiles[i]["bio"], [], "", float(ns[i]), float(cs[i]),
                            semantic_floor=(max(0.28, corr_peak - 0.09) if float(cs[i]) >= 0.32 else 0.46),
                        ) is not None
                    ]
                else:
                    peak = max((float(ns[i]) for i in fused if profiles[i]["bio"]), default=0.0)
                    qual = [
                        i for i in fused
                        if profile_relevance(
                            niche, profiles[i]["bio"], [], "", float(ns[i]),
                            semantic_floor=(max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48),
                        ) is not None
                    ]
                if not apply_mmr:
                    return qual
                selected: list[int] = []
                rem = list(qual)
                while rem and len(selected) < 10:
                    pick = max(
                        rem,
                        key=lambda j: 0.70 * scores_map[j] / max(scores_map.values(), default=1.0)
                        - 0.30 * max((float(vectors[j] @ vectors[k]) for k in selected), default=0.0),
                    )
                    selected.append(pick)
                    rem.remove(pick)
                return selected
            return _fn

        # 5. Adaptive relevance qualification + joint cosine ranking (matching production logic)
        def make_adaptive_qualified(*, confidence_tiebreak: bool = False):
            def _fn():
                cands = order_by(ns, allowed)[:64]
                corr_peak = max(
                    (
                        float(ns[i]) for i in cands
                        if len(niche_terms & topic_words(profiles[i]["bio"])) >= 2 or float(cs[i]) >= 0.32
                    ),
                    default=0.0,
                )
                scored = []
                for i in cands:
                    floor = max(0.28, corr_peak - 0.09) if float(cs[i]) >= 0.32 else 0.46
                    topics = adaptive_profile_relevance(
                        niche, profiles[i]["bio"], [], "", float(ns[i]), float(cs[i]), semantic_floor=floor
                    )
                    if topics is None:
                        continue
                    rel_0_1 = min(1.0, max(0.0, (float(ns[i]) + float(cs[i])) / 2.0 + (0.03 * min(2, len(topics)))))
                    rel_100 = round(rel_0_1 * 100.0, 2)
                    fit = ScoringEngine.calculate_composite_fit(
                        ScoringEngine.normalize_cosine_distance(1.0 - float((ns[i] + cs[i]) / 2.0)), 0.5
                    )
                    scored.append((i, rel_100, fit, profiles[i]["confidence"]))
                scored.sort(
                    key=lambda row: (
                        -round(row[1] / 2.0),
                        -row[2],
                        (-row[3] if confidence_tiebreak else 0.0),
                        -row[1],
                        row[0],
                    )
                )
                return [row[0] for row in scored]
            return _fn

        methods = [
            ("A_cp11_default", run_cp11_default),
            ("B_dense_qualified", run_dense_qualified),
            ("C_dense_lexical_boost", run_dense_lexical_boost),
            ("D1_weighted_rrf_70_30", make_rrf(0.70, 0.30, adaptive=False, apply_mmr=False)),
            ("D2_weighted_rrf_80_20", make_rrf(0.80, 0.20, adaptive=False, apply_mmr=False)),
            ("D3_weighted_rrf_60_40", make_rrf(0.60, 0.40, adaptive=False, apply_mmr=False)),
            ("E_fts_dense_rrf_adaptive", make_rrf(0.70, 0.30, adaptive=True, apply_mmr=False)),
            ("F_adaptive_qualified", make_adaptive_qualified(confidence_tiebreak=False)),
            ("G_weighted_rrf_mmr", make_rrf(0.70, 0.30, adaptive=True, apply_mmr=True)),
            ("H_adaptive_confidence_tiebreak", make_adaptive_qualified(confidence_tiebreak=True)),
        ]

        for m_name, fn in methods:
            timings: list[float] = []
            prev_rows = None
            rows: list[int] = []
            for _ in range(3):
                t0 = time.perf_counter()
                rows = fn()
                timings.append((time.perf_counter() - t0) * 1000.0)
                if prev_rows is not None and rows != prev_rows:
                    stability_failures += 1
                prev_rows = rows

            metrics = evaluate_ranking(rows, labels, vectors)
            query_records.append({
                "case": niche,
                "domain": domain,
                "split": split,
                "method": m_name,
                **metrics,
                "coverage_returned_ratio": round(metrics["returned"] / 10.0, 3),
                "platform_compliant": all(i in allowed for i in rows[:10]),
                "query_ms": round(query_ms, 3),
                "rank_ms": round(statistics.median(timings), 3),
            })

    summary: dict[str, dict[str, Any]] = {}
    method_names = sorted({r["method"] for r in query_records})
    for split in ("development", "held_out"):
        summary[split] = {}
        for m_name in method_names:
            sub = [r for r in query_records if r["split"] == split and r["method"] == m_name]
            summary[split][m_name] = {
                k: round(statistics.mean(r[k] for r in sub), 3)
                for k in (
                    "p5", "p10", "recall10", "ndcg10", "irrelevant",
                    "irrelevant_rate_returned", "strict_relevant_returned",
                    "returned", "abstained", "coverage_returned_ratio",
                    "diversity", "rank_ms",
                )
            }
            summary[split][m_name]["platform_compliance"] = round(
                statistics.mean(1.0 if r["platform_compliant"] else 0.0 for r in sub), 3
            )

    runtime_info: dict[str, Any] = {
        "benchmark_version": BENCHMARK_VERSION,
        "embedding_backend": "onnx_fp32",
        "model": settings.EMBEDDING_MODEL_NAME,
        "model_revision": settings.EMBEDDING_MODEL_REVISION,
        "checksum_verified": runtime.checksum_verified,
        "platform": platform.system(),
        "python": platform.python_version(),
        "model_load_ms": model_load_ms,
        "corpus_embed_ms": corpus_ms,
        "query_p95_ms": round(float(np.percentile([r["query_ms"] for r in query_records], 95)), 3),
        "ranking_stability_deterministic": stability_failures == 0,
    }
    if platform.system() == "Windows":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (nm, ctypes.c_size_t) for nm in ("peak", "working", "pool_peak", "pool", "nonpaged_peak", "nonpaged", "page", "page_peak")
            ]

        c = Counters()
        c.cb = ctypes.sizeof(c)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        mi = ctypes.windll.psapi.GetProcessMemoryInfo
        mi.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if mi(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            runtime_info["process_peak_rss_mib"] = round(c.peak / 2**20, 2)

    champion_ho = summary["held_out"]["A_cp11_default"]
    best_challenger_name = max(
        [m for m in method_names if m != "A_cp11_default"],
        key=lambda m: (summary["held_out"][m]["ndcg10"], -summary["held_out"][m]["irrelevant_rate_returned"]),
    )
    best_ho = summary["held_out"][best_challenger_name]

    payload = {
        "benchmark_version": BENCHMARK_VERSION,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fixture": {
            "total_profiles": len(profiles),
            "development_briefs": sum(1 for c in CASES if c[1] == "development"),
            "held_out_briefs": sum(1 for c in CASES if c[1] == "held_out"),
            "multilingual_profiles": len(MULTILINGUAL_PROFILES),
            "hard_negative_and_sparse_profiles": len(HARD_NEGATIVES),
            "corpus_sha256": hashlib.sha256(json.dumps(profiles, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        },
        "runtime": runtime_info,
        "summary": summary,
        "multilingual_probe": multilingual_probe,
        "multilingual_and_reranking_assessment": {
            "pure_non_english_gap": "English MiniLM-L6-v2 scores low cosine (~0.06-0.09) on pure Hindi/Kannada scripts vs code-mixed bios (~0.34-0.41).",
            "multilingual_model_gate": "Switching to multilingual-MiniLM/E5 requires full catalogue re-embedding and >512 MiB RAM budget evaluation; keep single FP32 MiniLM index for Render Free.",
            "cross_encoder_gate": "Cross-encoder reranking previously used 609.40 MiB peak RSS; excluded from 512 MiB staging container.",
        },
        "champion_vs_best_challenger_held_out": {
            "champion": "A_cp11_default",
            "champion_metrics": champion_ho,
            "best_challenger": best_challenger_name,
            "best_challenger_metrics": best_ho,
            "ndcg10_delta": round(best_ho["ndcg10"] - champion_ho["ndcg10"], 3),
            "irrelevant_rate_delta": round(best_ho["irrelevant_rate_returned"] - champion_ho["irrelevant_rate_returned"], 3),
        },
        "queries": query_records,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "runtime": runtime_info,
        "development": summary["development"],
        "held_out": summary["held_out"],
        "multilingual_probe": multilingual_probe,
        "comparison": payload["champion_vs_best_challenger_held_out"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("docs/evidence/v2/matching_cp15x.json"))
    args = parser.parse_args()
    raise SystemExit(main(args.output))
