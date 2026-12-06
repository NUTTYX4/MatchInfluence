"""
CP-11C Corrected Offline V2 Matching & Shortlist Optimizer Benchmark.

Fixes all review-identified limitations:
- 5 tuning briefs + 10 genuinely unseen held-out briefs across 5 domains (15 total).
- Zero repeated exact query wording in positive profiles (paraphrases only).
- Includes English, Kannada, Hindi, mixed-language, sparse, mixed-topic, and cross-domain hard negatives.
- Implements real weighted RRF (70:30, 80:20, 60:40), dense-primary + lexical boost,
  qualified weighted RRF + MMR, exact CP-11 dual-query qualification, and optional qualified cross-encoder.
- Measures P@5, P@10, Recall@10, NDCG@10, irrelevant count, irrelevant rate among returned,
  strict relevant returned, abstention frequency, diversity, platform compliance, latency, and RSS.
- Validates `optimize_shortlist_dp` against exact brute-force oracle at N=10 and benchmarks N=10, 25, 50.
"""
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
from pathlib import Path

import numpy as np

from app.services.relevance import profile_relevance, topic_words
from app.services.scoring import ScoringEngine
from app.services.shortlist_optimizer import (
    ShortlistCandidate,
    optimize_shortlist_bruteforce,
    optimize_shortlist_dp,
)

BENCHMARK_VERSION = "v2.1-cp11c"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# (domain, split, niche_query, brief_audience, paraphrases_strict_2, partials_1)
# Positive profiles NEVER copy exact niche_query wording verbatim.
CASES = [
    # --- 5 Tuning / Development Briefs (1 per domain) ---
    ("tech", "development", "wireless headphones", "commuters seeking active noise cancelling earbuds",
     ["Tests Bluetooth over-ear cans, microphone clarity and flight cabin silence",
      "Measures battery endurance and soundstage on cord-free personal listening gear"],
     ["Unboxes smartphones, USB chargers and everyday pocket accessories",
      "Covers general home office desks and monitor arms"]),
    ("fashion", "development", "budget streetwear", "college students shopping affordable urban outfits",
     ["Styles thrifted oversized hoodies, cargo trousers and low-cost sneaker rotations",
      "Curates campus-ready skate looks and secondhand graphic tees under forty dollars"],
     ["Organizes minimalist closets and seasonal capsule wardrobes",
      "Reviews luxury runway silhouettes and designer leather bags"]),
    ("food", "development", "independent coffee shops", "espresso lovers exploring neighborhood cafes",
     ["Visits small-batch roasteries, grades pour-over brews and flaky morning croissants",
      "Documents artisan espresso bars and specialty latte menus across city districts"],
     ["Bakes sourdough loaves and weekend pastries in a home kitchen",
      "Explores night-time street snacks and spicy noodle stalls"]),
    ("education", "development", "beginner python coding", "first-time learners building programming fundamentals",
     ["Guides newcomers through variables, loops, debugging drills and first command-line scripts",
      "Walks absolute novices step-by-step through foundational software logic and syntax exercises"],
     ["Coaches senior engineers on distributed systems interviews and career ladders",
      "Reviews ergonomic chairs and mechanical desk accessories for programmers"]),
    ("travel", "development", "family road trips", "parents planning weekend driving itineraries with kids",
     ["Maps kid-friendly highway stops, national park cabins and two-day car adventures",
      "Shares stroller-accessible scenic routes and budget motels for travelling households"],
     ["Vlogs solo luxury airport lounges and business-class long-haul flights",
      "Photographs architectural landmarks on solo European backpacking trips"]),

    # --- 10 Held-Out Unseen Briefs (2 per domain) ---
    ("tech", "held_out", "mechanical keyboard repair", "enthusiasts fixing switches and soldering boards",
     ["Restores dead PCBs, desolders tactile switches and tunes rattling stabilizers",
      "Teaches multimeter diagnostics and hot-swap socket replacement for typing boards"],
     ["Showcases pastel keycap sets and aesthetic desk mats",
      "Reviews prebuilt gaming mice and curved esports monitors"]),
    ("tech", "held_out", "portable solar power", "off-grid campers charging laptops outdoors",
     ["Load-tests foldable photovoltaic panels and LiFePO4 battery stations in remote campsites",
      "Measures watt-hour efficiency of compact sun-charged generators for van workstations"],
     ["Covers smart home thermostats and indoor Wi-Fi mesh routers",
      "Reviews hiking boots and ultralight rain jackets"]),
    ("fashion", "held_out", "garment mending", "readers repairing worn denim and extending clothing life",
     ["Demonstrates sashiko darning, invisible seam patching and zipper swaps on torn jackets",
      "Teaches hand-stitching techniques that rescue frayed knitwear and vintage jeans"],
     ["Shows thrift-store hauls and fast-fashion seasonal lookbooks",
      "Covers interior linen curtains and ceramic home decor"]),
    ("fashion", "held_out", "modest workwear", "professionals dressing for conservative corporate offices",
     ["Pairs tailored high-neck blouses, wide-leg trousers and structured blazers for boardrooms",
      "Curates breathable full-sleeve office ensembles suitable for formal client meetings"],
     ["Features festival swimwear and neon weekend clubwear",
      "Discusses productivity apps and remote work calendars"]),
    ("food", "held_out", "plant-based restaurants", "diners seeking vegan menus and meatless takeout",
     ["Reviews dairy-free ramen bowls, seitan burgers and neighborhood herbivore bistros",
      "Ranks animal-free tasting menus and meatless brunch spots across metro areas"],
     ["Cooks quick weeknight chicken stir-fries and barbecue ribs at home",
      "Covers organic backyard vegetable gardening and compost bins"]),
    ("food", "held_out", "fermented baking", "home bakers mastering wild-yeast loaves and starters",
     ["Maintains rye levain cultures, scores crusty boules and troubleshoots hydration crumb",
      "Explains overnight cold-proofing schedules for naturally leavened artisan flatbreads"],
     ["Decorates buttercream birthday cakes and chocolate cupcakes",
      "Reviews espresso grinders and specialty tea blends"]),
    ("education", "held_out", "web accessibility", "frontend engineers auditing ARIA and screen readers",
     ["Demonstrates NVDA screen-reader flows, keyboard focus traps and semantic HTML landmarks",
      "Audits WCAG contrast ratios and accessible modal dialogs for production web apps"],
     ["Builds WebGL 3D shaders and CSS particle animations",
      "Explains SQL database indexing and Docker container networking"]),
    ("education", "held_out", "data visualization", "analysts crafting clear charts and executive dashboards",
     ["Critiques misleading axes, builds readable small-multiple plots and colorblind-safe palettes",
      "Teaches statistical storytelling with uncluttered bar charts and annotated scatterplots"],
     ["Covers machine learning GPU clusters and CUDA kernel tuning",
      "Publishes graphic design logo typography tutorials"]),
    ("travel", "held_out", "car-free rail trips", "travelers planning regional train weekend escapes",
     ["Designs station-to-station scenic transit loops, sleeper-car tips and walkable old towns",
      "Explores mountain villages reachable solely by regional commuter trains and ferries"],
     ["Photographs freight locomotives and historic steam engine museums",
      "Reviews SUV roof racks and off-road desert tires"]),
    ("travel", "held_out", "accessible solo travel", "wheelchair users navigating barrier-free destinations",
     ["Audits step-free hotel showers, curb-cut transit ramps and roll-in museum entrances",
      "Documents mobility-friendly coastal promenades and adaptive tour operators abroad"],
     ["Compares ultra-steep alpine mountaineering trails and backcountry scrambling",
      "Reviews carry-on luggage packing cubes and travel credit cards"]),
]

# Multilingual & mixed-language evaluation profiles (English, Kannada, Hindi, mixed)
MULTILINGUAL_PROFILES = [
    ("ml_kn_tech", "youtube", "ಕನ್ನಡದಲ್ಲಿ ಮೊಬೈಲ್ ಮತ್ತು ಹೆಡ್‌ಫೋನ್ ವಿಮರ್ಶೆಗಳು. Bluetooth earbuds and noise cancelling tests in Kannada.", 0, 2),
    ("ml_hi_food", "instagram", "दिल्ली के बेहतरीन कैफे और कॉफी शॉप रिव्यू। Independent espresso bars and pastry tastings in Hindi.", 2, 2),
    ("ml_hi_pure", "youtube", "शुरुआती लोगों के लिए पायथन प्रोग्रामिंग और कोडिंग ट्यूटोरियल हिंदी में", 3, 2),
    ("ml_kn_pure", "youtube", "ಕುಟುಂಬದೊಂದಿಗೆ ವಾರಾಂತ್ಯದ ರಸ್ತೆ ಪ್ರವಾಸ ಮತ್ತು ಪ್ರವಾಸಿ ತಾಣಗಳ ಮಾಹಿತಿ", 4, 2),
]

# Cross-domain hard negatives sharing surface words + sparse/empty profiles
HARD_NEGATIVES = [
    ("hn_cargo", "youtube", "Rail freight timetables for industrial cargo shipment and warehouse logistics"),
    ("hn_code_slips", "instagram", "Color coding reservation slips and seating charts for banquet halls"),
    ("hn_kb_music", "youtube", "Sampling mechanical keyboard clicks as percussion loops in electronic music"),
    ("hn_med_garment", "instagram", "Sterile surgical garments and hospital linen repair for medical clinics"),
    ("hn_solar_astro", "youtube", "Telescopic solar flare photography and deep-space astrophysics lectures"),
    ("hn_sparse_1", "instagram", ""),
    ("hn_sparse_2", "youtube", "Daily vlogs"),
    ("hn_mixed_noise", "instagram", "Lifestyle updates, random quotes, giveaways and daily selfies"),
]

PLATFORMS = ("instagram", "youtube")


def tokenize(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.casefold())


def build_corpus():
    profiles = []
    for topic_idx, (domain, split, niche, brief, strict_bios, partial_bios) in enumerate(CASES):
        for j, bio in enumerate(strict_bios):
            for plat in PLATFORMS:
                profiles.append({
                    "id": f"c_{topic_idx}_s{j}_{plat}",
                    "topic": topic_idx,
                    "grade": 2,
                    "platform": plat,
                    "bio": bio,
                    "lang": "en",
                })
        for j, bio in enumerate(partial_bios):
            for plat in PLATFORMS:
                profiles.append({
                    "id": f"c_{topic_idx}_p{j}_{plat}",
                    "topic": topic_idx,
                    "grade": 1,
                    "platform": plat,
                    "bio": bio,
                    "lang": "en",
                })
    for pid, plat, bio, topic_idx, grade in MULTILINGUAL_PROFILES:
        profiles.append({
            "id": pid,
            "topic": topic_idx,
            "grade": grade,
            "platform": plat,
            "bio": bio,
            "lang": "multilingual",
        })
    for pid, plat, bio in HARD_NEGATIVES:
        profiles.append({
            "id": pid,
            "topic": -1,
            "grade": 0,
            "platform": plat,
            "bio": bio,
            "lang": "en",
        })
    return profiles


def evaluate_ranking(rows: list[int], labels: dict[int, int], vectors: np.ndarray) -> dict:
    top10 = rows[:10]
    returned = len(top10)

    def prec(k: int) -> float:
        return sum(labels[i] == 2 for i in rows[:k]) / k

    def dcg(vals: list[int]) -> float:
        return sum((2 ** g - 1) / math.log2(r + 2) for r, g in enumerate(vals))

    total_rel = max(1, sum(g == 2 for g in labels.values()))
    ideal = dcg(sorted(labels.values(), reverse=True)[:10])
    ndcg10 = dcg([labels[i] for i in top10]) / ideal if ideal > 0 else 0.0
    irrel_count = sum(labels[i] == 0 for i in top10)
    irrel_rate = (irrel_count / returned) if returned > 0 else 0.0
    strict_rel_returned = sum(labels[i] == 2 for i in top10)

    # Diversity = 1 - mean pairwise cosine among returned items
    if returned >= 2:
        sub = vectors[top10]
        sim_mat = sub @ sub.T
        tri = sim_mat[np.triu_indices(returned, k=1)]
        diversity = float(1.0 - np.mean(tri))
    else:
        diversity = 1.0

    return {
        "p5": prec(5),
        "p10": prec(10),
        "recall10": strict_rel_returned / total_rel,
        "ndcg10": ndcg10,
        "irrelevant": irrel_count,
        "irrelevant_rate_returned": irrel_rate,
        "strict_relevant_returned": strict_rel_returned,
        "returned": returned,
        "abstained": 1.0 if returned < 10 else 0.0,
        "diversity": round(diversity, 4),
    }


def benchmark_shortlist_optimizer() -> dict:
    rng = np.random.default_rng(20261206)
    results = {}

    # 1. Exactness validation at N=10 against brute-force oracle (includes dominated items & unknown rates)
    cands_10 = [
        ShortlistCandidate("c1", "youtube", 920, 8000, "USD", ("video",)),
        ShortlistCandidate("c2", "youtube", 740, 5000, "USD", ("video",)),
        ShortlistCandidate("c3", "instagram", 720, 5000, "USD", ("video", "reel")),
        ShortlistCandidate("c4", "youtube", 510, 4000, "USD", ("video",)),
        ShortlistCandidate("c5", "youtube", 490, 3000, "USD", ("video",)),
        ShortlistCandidate("c6", "instagram", 480, 3000, "USD", ("video",)),
        ShortlistCandidate("c7", "youtube", 410, 2000, "USD", ("video",)),
        ShortlistCandidate("c8", "youtube", 990, None, "USD", ("video",)),  # Unknown rate -> excluded
        ShortlistCandidate("c9", "youtube", 880, 4000, "INR", ("video",)),  # Wrong currency -> excluded
        ShortlistCandidate("c10", "instagram", 850, 4500, "USD", ("story",)),  # Wrong deliverable -> excluded
    ]
    t0 = time.perf_counter()
    dp10 = optimize_shortlist_dp(cands_10, budget_minor=10000, currency="USD", max_creators=3, required_deliverable="video")
    dp10_ms = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    bf10 = optimize_shortlist_bruteforce(cands_10, budget_minor=10000, currency="USD", max_creators=3, required_deliverable="video")
    bf10_ms = (time.perf_counter() - t0) * 1000

    assert dp10.total_relevance_score == bf10.total_relevance_score
    assert dp10.total_cost_minor == bf10.total_cost_minor
    assert dp10.selected_ids == bf10.selected_ids

    results["oracle_validation_n10"] = {
        "exact_match_with_bruteforce": True,
        "selected_ids": list(dp10.selected_ids),
        "total_relevance_score": dp10.total_relevance_score,
        "total_cost_minor": dp10.total_cost_minor,
        "budget_minor": dp10.budget_minor,
        "excluded_unpriced": list(dp10.excluded_unpriced_ids),
        "excluded_ineligible": list(dp10.excluded_ineligible_ids),
        "dp_ms": round(dp10_ms, 3),
        "bruteforce_ms": round(bf10_ms, 3),
    }

    # 2. Runtime scaling at N=10, 25, 50
    scaling = []
    for n in (10, 25, 50):
        synth = [
            ShortlistCandidate(
                creator_id=f"s_{i}",
                platform="youtube" if i % 2 == 0 else "instagram",
                relevance_score=int(rng.integers(400, 960)),
                rate_minor=int(rng.integers(5, 45)) * 500,
                currency="USD",
                deliverables=("post",),
            )
            for i in range(n)
        ]
        times = []
        last_res = None
        for _ in range(5):
            t0 = time.perf_counter()
            last_res = optimize_shortlist_dp(synth, budget_minor=25000, currency="USD", max_creators=5)
            times.append((time.perf_counter() - t0) * 1000)
        scaling.append({
            "candidates": n,
            "median_ms": round(statistics.median(times), 3),
            "selected_count": len(last_res.selected_ids) if last_res else 0,
            "total_cost_minor": last_res.total_cost_minor if last_res else 0,
            "method": last_res.method if last_res else "",
        })
    results["scaling"] = scaling
    return results


def main(output: Path, cross_encoder: Path | None):
    from sentence_transformers import CrossEncoder, SentenceTransformer
    from torch import set_num_threads

    set_num_threads(2)
    t0 = time.perf_counter()
    model = SentenceTransformer(MODEL_NAME, device="cpu", local_files_only=True)
    load_ms = (time.perf_counter() - t0) * 1000

    profiles = build_corpus()
    docs = [f"Platform: {p['platform']}. Bio: {p['bio']}" for p in profiles]
    t0 = time.perf_counter()
    vectors = model.encode(docs, normalize_embeddings=True, show_progress_bar=False)
    corpus_ms = (time.perf_counter() - t0) * 1000

    tokens = [Counter(tokenize(d)) for d in docs]
    idf = Counter(w for bag in tokens for w in bag)
    lengths = np.array([max(1, sum(bag.values())) for bag in tokens], dtype=float)
    avg_len = float(lengths.mean())

    reranker = None
    ce_load_ms = None
    if cross_encoder and cross_encoder.exists():
        t0 = time.perf_counter()
        reranker = CrossEncoder(str(cross_encoder), device="cpu", local_files_only=True, max_length=128)
        ce_load_ms = round((time.perf_counter() - t0) * 1000, 2)

    def bm25_scores(q_text: str) -> np.ndarray:
        scores = np.zeros(len(docs), dtype=float)
        for w in set(tokenize(q_text)):
            tf = np.array([bag[w] for bag in tokens], dtype=float)
            weight = math.log1p((len(docs) - idf[w] + 0.5) / (idf[w] + 0.5))
            scores += weight * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths / avg_len))
        return scores

    def order_by(scores_vec, allowed):
        return sorted(allowed, key=lambda i: (-float(scores_vec[i]), i))

    query_records = []
    multilingual_probe = []

    for topic_idx, (domain, split, niche, brief, _, _) in enumerate(CASES):
        required_plat = PLATFORMS[topic_idx % 2] if topic_idx % 4 == 0 else None
        allowed = [i for i, p in enumerate(profiles) if required_plat is None or p["platform"] == required_plat]
        labels = {i: (profiles[i]["grade"] if profiles[i]["topic"] == topic_idx else 0) for i in allowed}

        t0 = time.perf_counter()
        nv, cv = model.encode([niche, f"Niche: {niche}. Audience: {brief}."], normalize_embeddings=True, show_progress_bar=False)
        query_ms = (time.perf_counter() - t0) * 1000

        ns = vectors @ nv
        cs = vectors @ cv
        lex = bm25_scores(f"{niche} {brief}")

        # Track multilingual retrieval behavior on MiniLM-L6-v2
        for i in allowed:
            if profiles[i]["lang"] == "multilingual" and profiles[i]["topic"] == topic_idx:
                multilingual_probe.append({
                    "profile_id": profiles[i]["id"],
                    "niche": niche,
                    "niche_cosine": round(float(ns[i]), 4),
                    "context_cosine": round(float(cs[i]), 4),
                    "qualified_by_cp11": profile_relevance(niche, profiles[i]["bio"], [], "", float(ns[i])) is not None,
                })

        # A. Exact CP-11 dual-query relevance-qualified algorithm
        def cp11_production():
            cands = order_by(ns, allowed)[:64]
            peak = max((float(ns[i]) for i in cands if profiles[i]["bio"]), default=0.0)
            qualified = []
            for i in cands:
                floor = max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48
                if profile_relevance(niche, profiles[i]["bio"], [], "", float(ns[i]), semantic_floor=floor) is not None:
                    qualified.append(i)
            return sorted(
                qualified,
                key=lambda i: (
                    -round(float(ns[i]) * 10),
                    -ScoringEngine.calculate_composite_fit(
                        ScoringEngine.normalize_cosine_distance(1.0 - float((ns[i] + cs[i]) / 2.0)), 0.5
                    ),
                    -float(cs[i]),
                    i,
                ),
            )

        # B. Dense retrieval + qualification
        def dense_qualified():
            cands = order_by(cs, allowed)[:64]
            peak = max((float(ns[i]) for i in cands if profiles[i]["bio"]), default=0.0)
            return [
                i for i in cands
                if profile_relevance(niche, profiles[i]["bio"], [], "", float(ns[i]), semantic_floor=max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48) is not None
            ]

        # C. Dense-primary with lexical boost + qualification
        def dense_lexical_boost():
            q_terms = topic_words(f"{niche} {brief}")
            pool = dense_qualified()
            return sorted(
                pool,
                key=lambda i: (
                    -(float(cs[i]) + min(0.08, 0.025 * len(q_terms & topic_words(profiles[i]["bio"])))),
                    i,
                ),
            )

        # D. Weighted RRF (actually weighted!) + qualification
        def make_weighted_rrf(w_dense: float, w_lex: float, apply_mmr: bool = False):
            def _run():
                d_rank = order_by(cs, allowed)[:32]
                l_rank = [i for i in order_by(lex, allowed) if lex[i] > 0][:32]
                scores_map: dict[int, float] = {}
                for r, i in enumerate(d_rank, 1):
                    scores_map[i] = scores_map.get(i, 0.0) + w_dense / (60.0 + r)
                for r, i in enumerate(l_rank, 1):
                    scores_map[i] = scores_map.get(i, 0.0) + w_lex / (60.0 + r)
                fused = sorted(scores_map, key=lambda i: (-scores_map[i], i))
                peak = max((float(ns[i]) for i in fused if profiles[i]["bio"]), default=0.0)
                qual = [
                    i for i in fused
                    if profile_relevance(niche, profiles[i]["bio"], [], "", float(ns[i]), semantic_floor=max(0.27, peak - 0.08) if float(cs[i]) >= 0.36 else 0.48) is not None
                ]
                if not apply_mmr:
                    return qual
                selected = []
                rem = list(qual)
                while rem and len(selected) < 10:
                    pick = max(
                        rem,
                        key=lambda j: 0.80 * float(cs[j]) - 0.20 * max((float(vectors[j] @ vectors[k]) for k in selected), default=0.0),
                    )
                    selected.append(pick)
                    rem.remove(pick)
                return selected
            return _run

        methods = [
            ("A_cp11_production", cp11_production),
            ("B_dense_qualified", dense_qualified),
            ("C_dense_lexical_boost", dense_lexical_boost),
            ("D1_weighted_rrf_70_30", make_weighted_rrf(0.70, 0.30, False)),
            ("D2_weighted_rrf_80_20", make_weighted_rrf(0.80, 0.20, False)),
            ("D3_weighted_rrf_60_40", make_weighted_rrf(0.60, 0.40, False)),
            ("E_weighted_rrf_70_30_mmr", make_weighted_rrf(0.70, 0.30, True)),
        ]
        if reranker is not None:
            def ce_qualified():
                pool = make_weighted_rrf(0.70, 0.30, False)()[:12]
                if not pool:
                    return []
                ce_scores = reranker.predict([(f"{niche}. {brief}", docs[i]) for i in pool], show_progress_bar=False)
                return [pool[k] for k in sorted(range(len(pool)), key=lambda k: (-float(ce_scores[k]), k)) if float(ce_scores[k]) > -2.0]
            methods.append(("F_qualified_cross_encoder", ce_qualified))

        for m_name, fn in methods:
            timings = []
            rows = []
            for _ in range(3):
                t0 = time.perf_counter()
                rows = fn()
                timings.append((time.perf_counter() - t0) * 1000)
            m = evaluate_ranking(rows, labels, vectors)
            query_records.append({
                "case": niche,
                "domain": domain,
                "split": split,
                "method": m_name,
                **m,
                "platform_compliant": all(i in allowed for i in rows[:10]),
                "query_ms": round(query_ms, 3),
                "rank_ms": round(statistics.median(timings), 3),
            })

    summary = {}
    method_names = sorted({r["method"] for r in query_records})
    for split in ("development", "held_out"):
        summary[split] = {}
        for m_name in method_names:
            sub = [r for r in query_records if r["split"] == split and r["method"] == m_name]
            summary[split][m_name] = {
                k: round(statistics.mean(r[k] for r in sub), 3)
                for k in ("p5", "p10", "recall10", "ndcg10", "irrelevant", "irrelevant_rate_returned", "strict_relevant_returned", "returned", "abstained", "diversity", "rank_ms")
            }
            summary[split][m_name]["platform_compliance"] = round(statistics.mean(1.0 if r["platform_compliant"] else 0.0 for r in sub), 3)

    runtime = {
        "benchmark_version": BENCHMARK_VERSION,
        "model": MODEL_NAME,
        "platform": platform.system(),
        "python": platform.python_version(),
        "encode_threads": 2,
        "model_load_ms": round(load_ms, 2),
        "corpus_embed_ms": round(corpus_ms, 2),
        "query_p95_ms": round(float(np.percentile([r["query_ms"] for r in query_records], 95)), 3),
        "cross_encoder_load_ms": ce_load_ms,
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
            runtime["process_peak_rss_mib"] = round(c.peak / 2**20, 2)
            runtime["final_working_set_mib"] = round(c.working / 2**20, 2)

    payload = {
        "benchmark_version": BENCHMARK_VERSION,
        "fixture": {
            "total_profiles": len(profiles),
            "development_briefs": sum(1 for c in CASES if c[1] == "development"),
            "held_out_briefs": sum(1 for c in CASES if c[1] == "held_out"),
            "multilingual_profiles": len(MULTILINGUAL_PROFILES),
            "hard_negative_and_sparse_profiles": len(HARD_NEGATIVES),
            "corpus_sha256": hashlib.sha256(json.dumps(profiles, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        },
        "runtime": runtime,
        "summary": summary,
        "multilingual_probe": multilingual_probe,
        "shortlist_optimizer": benchmark_shortlist_optimizer(),
        "queries": query_records,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"held_out": summary["held_out"], "multilingual_probe": multilingual_probe, "shortlist_optimizer": payload["shortlist_optimizer"], "runtime": runtime}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("docs/evidence/v2/matching.json"))
    parser.add_argument("--cross-encoder", type=Path, default=None)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["ANONYMIZED_TELEMETRY"] = "false"
    main(args.output, args.cross_encoder)
