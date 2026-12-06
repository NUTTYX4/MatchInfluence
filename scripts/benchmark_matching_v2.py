"""Offline V2 ranking experiment. Uses authored fixtures and locally cached weights."""
import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import time
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np

from app.services.relevance import profile_relevance
from app.services.scoring import ScoringEngine

# Each row defines a brief, a paraphrase and a partially relevant description.
# The first row in each domain is development. The second is held out.
CASES = [
    ("consumer audio", "Wireless headphones and earbud buying advice", "Tests Bluetooth listening gear, comfort and noise cancelling", "Reviews phones and portable accessories"),
    ("keyboard repair", "Mechanical keyboard repair and switch replacement", "Restores broken typing boards, solders contacts and replaces key switches", "Shows desk setups and custom keycaps"),
    ("streetwear", "Affordable streetwear outfits for students", "Styles inexpensive campus looks and thrifted urban clothing", "Shows wardrobe organization and occasional clothing picks"),
    ("sustainable clothing", "Repair and reuse of everyday garments", "Mends used clothing and teaches visible patchwork to extend garment life", "Features minimalist outfits and fabric shopping"),
    ("café discovery", "Cafes and independent coffee shops", "Visits local espresso bars and reviews their menus and pastries", "Cooks desserts and covers local food markets"),
    ("vegan dining", "Plant-based dining and restaurant reviews", "Samples vegan dishes from neighborhood restaurants and meatless takeout kitchens", "Publishes vegetable recipes for home cooks"),
    ("beginner coding", "Beginner programming and coding tutorials", "Teaches new learners to write their first programs and debug simple examples", "Discusses software careers and tech interview preparation"),
    ("web accessibility", "Accessible web design training for developers", "Demonstrates keyboard navigation, screen reader testing and semantic HTML", "Explains responsive CSS grids and frontend tooling"),
    ("family travel", "Domestic road trips and family travel", "Shares local driving itineraries and child-friendly weekend destinations", "Reviews restaurants encountered on long tours"),
    ("rail itineraries", "Train travel and car-free weekend itineraries", "Plans short trips by regional rail with station walks and transit maps", "Photographs heritage locomotives and railway stations"),
]
CONTEXTS = ("Independent creator.", "Weekly educational videos.", "Short practical demonstrations.", "Guides for first-time audiences.")
PLATFORMS = ("instagram", "youtube")


def order(scores, allowed):
    return sorted(allowed, key=lambda i: (-float(scores[i]), i))


def words(text):
    return re.findall(r"[^\W\d_]+", text.casefold())


def fixture():
    profiles = []
    for topic, (niche, brief, paraphrase, partial) in enumerate(CASES):
        for j, body in enumerate((paraphrase, brief, partial, partial, "")):
            for p, network in enumerate(PLATFORMS):
                profiles.append((topic, (2, 2, 1, 1, 0)[j], network,
                                 (body + ". " + CONTEXTS[(topic + j + p) % len(CONTEXTS)]) if body else "",
                                 (j + p) % 3))
    # Hard negatives share surface words across domains.
    profiles.extend([
        (-1, 0, "youtube", "Rail itineraries for industrial cargo shipment and warehouse logistics", 2),
        (-1, 0, "instagram", "Code words and color coding for restaurant reservation slips", 2),
        (-1, 0, "youtube", "Mechanical keyboards used as audio samples in a music studio", 2),
        (-1, 0, "instagram", "Repair uniforms and emergency garments for a hospital supply business", 2),
    ])
    return profiles


def quality(rows, labels):
    def at(k):
        return sum(labels[i] == 2 for i in rows[:k]) / k

    def dcg(values):
        return sum((2 ** grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(values))

    count = sum(grade == 2 for grade in labels.values())
    ideal = dcg(sorted(labels.values(), reverse=True)[:10])
    return dict(p5=at(5), p10=at(10), recall10=sum(labels[i] == 2 for i in rows[:10]) / count,
                ndcg10=dcg([labels[i] for i in rows[:10]]) / ideal,
                irrelevant=sum(labels[i] == 0 for i in rows[:10]), returned=min(len(rows), 10))


def shortlist_example():
    # Synthetic same-currency quotes. The last record intentionally has no usable rate.
    quotes = [("A", 80, 90, 6000), ("B", 50, 74, 5500), ("C", 50, 72, 4000),
              ("D", 40, 50, 2500), ("E", None, 99, None)]
    usable = [row for row in quotes if row[1] is not None]
    frontier = [row[0] for row in usable if not any(
        other[1] <= row[1] and other[2] >= row[2] and (other[1], other[2]) != (row[1], row[2])
        for other in usable
    )]
    budget = 100
    options = [group for size in (1, 2) for group in combinations(usable, size) if sum(row[1] for row in group) <= budget]
    optimum = max(options, key=lambda group: (sum(row[2] for row in group), -sum(row[1] for row in group)))
    return {"budget": budget, "first_by_match_score": usable[0][0],
            "pareto_frontier_cost_and_score": frontier, "combinations_checked": len(options),
            "highest_total_match_score": sum(row[2] for row in optimum),
            "shortlist": [row[0] for row in optimum], "shortlist_cost": sum(row[1] for row in optimum),
            "unknown_rates_excluded": len(quotes) - len(usable)}


def main(output, cross_encoder):
    from sentence_transformers import CrossEncoder, SentenceTransformer
    from torch import set_num_threads
    import chromadb

    set_num_threads(2)
    start = time.perf_counter()
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu", local_files_only=True)
    load_ms = (time.perf_counter() - start) * 1000
    profiles = fixture()
    docs = [f"Platform: {p}. Bio: {bio}" for _, _, p, bio, _ in profiles]
    start = time.perf_counter()
    vectors = model.encode(docs, normalize_embeddings=True, show_progress_bar=False)
    corpus_ms = (time.perf_counter() - start) * 1000
    tokens = [Counter(words(d)) for d in docs]
    idf = Counter(word for bag in tokens for word in bag)
    lengths = np.array([sum(bag.values()) for bag in tokens])
    reranker = None
    quantized = None
    cross_encoder_load_ms = None
    if cross_encoder:
        start = time.perf_counter()
        reranker = CrossEncoder(cross_encoder, device="cpu", local_files_only=True, max_length=128)
        cross_encoder_load_ms = (time.perf_counter() - start) * 1000
        quantized_weights = cross_encoder / "onnx/model_quint8_avx2.onnx"
        if quantized_weights.exists():
            quantized = CrossEncoder(cross_encoder, device="cpu", local_files_only=True, max_length=128,
                                     backend="onnx", model_kwargs={"file_name": "onnx/model_quint8_avx2.onnx",
                                                                   "provider": "CPUExecutionProvider"})

    def bm25(text):
        scores = np.zeros(len(docs))
        for word in set(words(text)):
            term = np.array([bag[word] for bag in tokens])
            weight = math.log1p((len(docs) - idf[word] + .5) / (idf[word] + .5))
            scores += weight * term * 2.2 / (term + 1.2 * (.25 + .75 * lengths / lengths.mean()))
        return scores

    results = []
    for topic, (niche, brief, _, _) in enumerate(CASES):
        required = PLATFORMS[(topic // 2) % 2] if topic % 3 == 0 else None
        allowed = [i for i, profile in enumerate(profiles) if required is None or profile[2] == required]
        labels = {i: profile[1] if profile[0] == topic else 0 for i, profile in enumerate(profiles) if i in allowed}
        start = time.perf_counter()
        nv, cv = model.encode([niche, f"Niche: {niche}. Audience: {brief}."], normalize_embeddings=True)
        ns, cs = vectors @ nv, vectors @ cv
        query_ms = (time.perf_counter() - start) * 1000

        def baseline():
            candidates = order(ns, allowed)[:64]
            peak = max(float(ns[i]) for i in candidates if profiles[i][3])
            def qualified(i):
                floor = max(.27, peak - .08) if cs[i] >= .36 else .48
                return profile_relevance(niche, profiles[i][3], [], "", float(ns[i]), semantic_floor=floor) is not None
            def key(i):
                # Production topical and composite order with equal, neutral business signals.
                semantic = ScoringEngine.normalize_cosine_distance(1 - float((ns[i] + cs[i]) / 2))
                fit = ScoringEngine.calculate_composite_fit(semantic, .5)
                return (-round(float(ns[i]) * 10), -fit, -semantic, i)
            return sorted(filter(qualified, candidates), key=key)

        rrf_scores = {}
        def fusion():
            lexical = bm25(niche + " " + brief)
            rrf_scores.clear()
            for ranking in (order(cs, allowed)[:24], [i for i in order(lexical, allowed) if lexical[i] > 0][:24]):
                for rank, i in enumerate(ranking, 1):
                    rrf_scores[i] = rrf_scores.get(i, 0) + 1 / (60 + rank)
            return sorted(rrf_scores, key=lambda i: (-rrf_scores[i], i))

        def qualified_fusion():
            # Thresholds are fixed before evaluation. Lexical corroboration uses production token rules.
            return [i for i in fusion() if profile_relevance(niche, profiles[i][3], [], "", float(ns[i])) is not None]

        def diversify():
            pool = qualified_fusion()
            selected = []
            while pool and len(selected) < 10:
                i = max(pool, key=lambda j: .8 * float(cs[j]) - .2 * max(
                    (float(vectors[j] @ vectors[k]) for k in selected), default=0.))
                selected.append(i)
                pool.remove(i)
            return selected

        def rerank(model):
            pool = fusion()[:12]
            scores = model.predict([(niche + ". " + brief, docs[i]) for i in pool], show_progress_bar=False)
            return [pool[i] for i in order(scores, range(len(pool)))]

        methods = [
            ("cp11_qualification_proxy", baseline), ("dense", lambda: order(cs, allowed)),
            ("bm25", lambda: order(bm25(niche + " " + brief), allowed)),
            ("rrf", fusion), ("rrf_qualified", qualified_fusion), ("rrf_qualified_mmr", diversify),
        ]
        if reranker is not None:
            methods.append(("rrf_cross_encoder_12", lambda: rerank(reranker)))
        if quantized is not None:
            methods.append(("rrf_quantized_onnx_12", lambda: rerank(quantized)))
        for name, run in methods:
            timings = []
            for _ in range(3):
                start = time.perf_counter()
                rows = run()
                timings.append((time.perf_counter() - start) * 1000)
            results.append(dict(case=niche, split="held_out" if topic % 2 else "development", method=name,
                                **quality(rows, labels), platform_compliant=all(i in allowed for i in rows[:10]),
                                eligible=len(allowed), strict_relevant=sum(grade == 2 for grade in labels.values()),
                                query_ms=round(query_ms, 3), rank_ms=round(statistics.median(timings), 3)))

    rng = np.random.default_rng(60011)
    flat = []
    for count in (500, 5000):
        corpus = rng.normal(size=(count, 384)).astype("float32")
        corpus /= np.linalg.norm(corpus, axis=1, keepdims=True)
        queries = rng.normal(size=(30, 384)).astype("float32")
        queries /= np.linalg.norm(queries, axis=1, keepdims=True)
        # Ephemeral collection stops the Rust process holding Windows folder locks.
        client = chromadb.EphemeralClient()
        name = f"v2-synthetic-{count}"
        start = time.perf_counter()
        col = client.create_collection(name, metadata={"hnsw:space": "cosine"})
        for a in range(0, count, 500):
            col.add(ids=[str(i) for i in range(a, min(a + 500, count))], embeddings=corpus[a:a + 500].tolist())
        build_ms = (time.perf_counter() - start) * 1000
        memory_bytes = corpus.nbytes
        times_exact, times_chroma, recalls = [], [], []
        for q in queries:
            start = time.perf_counter()
            best = np.argsort(-(corpus @ q), kind="stable")[:10]
            times_exact.append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            hit = col.query(query_embeddings=[q.tolist()], n_results=10, include=[])["ids"][0]
            times_chroma.append((time.perf_counter() - start) * 1000)
            recalls.append(len(set(map(str, best)) & set(hit)) / 10)
        client.delete_collection(name)
        flat.append(dict(rows=count, raw_vectors_bytes=memory_bytes, hnsw_build_ms=round(build_ms, 2),
                         numpy_p95_ms=round(float(np.percentile(times_exact, 95)), 3),
                         chroma_p95_ms=round(float(np.percentile(times_chroma, 95)), 3),
                         chroma_recall10=round(statistics.mean(recalls), 3)))

    summary = {}
    for split in ("development", "held_out"):
        summary[split] = {}
        for name, _ in methods:
            rows = [record for record in results if record["split"] == split and record["method"] == name]
            summary[split][name] = {key: round(statistics.mean(row[key] for row in rows), 3)
                                    for key in ("p5", "p10", "recall10", "ndcg10", "irrelevant", "returned", "rank_ms")}
            summary[split][name]["platform_compliance"] = statistics.mean(row["platform_compliant"] for row in rows)
    runtime = {"platform": platform.system(), "python": platform.python_version(), "encode_threads": 2,
               "model_load_ms": round(load_ms, 2), "corpus_embed_ms": round(corpus_ms, 2),
               "query_p95_ms": round(float(np.percentile([row["query_ms"] for row in results],95)), 3),
               "cross_encoder_load_ms": cross_encoder_load_ms}
    if platform.system() == "Windows":
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ("peak", "working", "pool_peak", "pool", "nonpaged_peak", "nonpaged", "page", "page_peak")
            ]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
        memory_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if memory_info(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            runtime.update(process_peak_rss_mib=round(counters.peak / 2**20, 2), final_working_set_mib=round(counters.working / 2**20, 2))
    qa = dict(corpus=len(profiles), split="first authored scenario per niche development; alternate subtopic held out",
              corpus_sha256=hashlib.sha256(json.dumps(profiles, ensure_ascii=False).encode()).hexdigest())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dict(fixture=qa, runtime=runtime, summary=summary, queries=results, vector_store=flat,
                                      shortlist_example=shortlist_example()),
                                 indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"held_out": summary["held_out"], "runtime": runtime, "store": flat}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cross-encoder", type=Path, help="Optional path to a local, reviewed model snapshot")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["ANONYMIZED_TELEMETRY"] = "false"
    main(args.output, args.cross_encoder)
