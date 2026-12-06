#!/usr/bin/env python3
"""
CP-15F — Deterministic Reusable Synthetic Creator Catalogue Generator.

Generates clearly labeled synthetic creator fixtures (never impersonating real
public influencers) at configurable sizes: 50, 100, 250, 500, 1000, 5000.

Features:
- Balanced across 5 domains (100 each at N=500):
    technology_gadgets, fashion_lifestyle, food_restaurants, education_coding, travel_lifestyle
- Balanced platforms (youtube, instagram) and audience tiers (nano, micro, mid, macro)
- Deliberate edge cases: detailed bios, sparse bios, multi-niche, paraphrased content,
  surface-keyword hard negatives, missing pricing, verified synthetic rates, missing
  engagement, missing geography, stale records, and English/Kannada/Hindi/mixed text.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

GENERATOR_VERSION = "cp15f-synthetic-v1"
DEFAULT_SEED = 20261206
SUPPORTED_SIZES = (50, 100, 250, 500, 1000, 5000)

DOMAINS: dict[str, dict[str, Any]] = {
    "technology_gadgets": {
        "tags": ["tech", "gadgets", "hardware", "audio", "workspace"],
        "bios": [
            "Reviews wireless noise-cancelling gear, mechanical keyboards, and ergonomic remote-work desk setups.",
            "Benchmarks ultrabook thermals, USB-C docks, and mirrorless camera lenses for working engineers.",
            "Compares budget smartphones, battery endurance, and everyday developer hardware accessories.",
            "हिंदी और इंग्लिश टेक रिव्यूअर — बजट ईयरबड्स, स्मार्टफोन कैमरा टेस्ट और वर्क फ्रॉम होम गैजेट्स.",
            "Explores smart home sensors, Wi-Fi mesh routers, and quiet desktop workstation builds.",
        ],
        "hard_negative": "Uses mechanical keyboard switches purely as percussive foley samples for ambient music tracks.",
    },
    "fashion_lifestyle": {
        "tags": ["fashion", "lifestyle", "handloom", "wardrobe", "styling"],
        "bios": [
            "Curates minimalist capsule wardrobes, breathable linen outfits, and sustainable cotton tailoring.",
            "Showcases South Indian handloom sarees, artisan weavers, and summer festive styling guides.",
            "Shares everyday workwear combinations, ethical footwear picks, and slow-fashion care tips.",
            "Documents modest contemporary silhouettes, neutral palettes, and small-batch textile studios.",
            "ಬೆಂಗಳೂರು ಫ್ಯಾಷನ್ ಮತ್ತು ಹ್ಯಾಂಡ್‌ಲೂಮ್ ಸ್ಟೈಲಿಂಗ್ — ಸುಸ್ಥಿರ ಬಟ್ಟೆ ಮತ್ತು ದೈನಂದಿನ ಲುಕ್‌ಬುಕ್.",
        ],
        "hard_negative": "Industrial loom machinery mechanic repairing factory weaving shuttles and motor belts.",
    },
    "food_restaurants": {
        "tags": ["food", "restaurants", "coffee", "cooking", "culinary"],
        "bios": [
            "Roasts single-origin beans and demonstrates V60 pour-over ratios and home espresso calibration.",
            "Explores neighborhood dosa stalls, heritage bakeries, and independent family-run kitchens.",
            "Creates 30-minute high-protein vegetarian meal prep bowls and regional spice pantry guides.",
            "ಬೆಂಗಳೂರು ಫುಡ್ ವ್ಲಾಗರ್ — ಸಾಂಪ್ರದಾಯಿಕ ತಿಂಡಿ, ಫಿಲ್ಟರ್ ಕಾಫಿ ಮತ್ತು ಸ್ಥಳೀಯ ಹೋಟೆಲ್ ವಿಮರ್ಶೆ.",
            "Bakes wild-yeast sourdough loaves and breaks down fermentation hydration for home kitchens.",
        ],
        "hard_negative": "Commercial restaurant POS software engineer writing kitchen receipt printer firmware.",
    },
    "education_coding": {
        "tags": ["education", "coding", "python", "data", "career"],
        "bios": [
            "Teaches Python fundamentals, SQL query design, and practical backend debugging for beginners.",
            "Breaks down system design, cloud architecture trade-offs, and technical interview preparation.",
            "Builds hands-on STEM robotics experiments and introductory algorithms for university students.",
            "हिंदी में कोडिंग ट्यूटोरियल — पायथन, डेटाबेस और वेब डेवलपमेंट प्रोजेक्ट गाइड.",
            "Explains applied statistics, data visualization literacy, and reproducible notebook workflows.",
        ],
        "hard_negative": "Historical cryptographer studying WWII telegraph cipher codes and museum manuscripts.",
    },
    "travel_lifestyle": {
        "tags": ["travel", "heritage", "trekking", "photography", "itineraries"],
        "bios": [
            "Plans slow rail itineraries across Karnataka heritage towns, homestays, and coastal trails.",
            "Documents Himalayan day treks, lightweight packing lists, and responsible mountain travel.",
            "Photographs historic architecture, sunrise street walks, and budget weekend road trips.",
            "ಬೆಂಗಳೂರು ಮತ್ತು ಮೈಸೂರು ಪ್ರವಾಸ ಮಾರ್ಗದರ್ಶಿ — ವಾರಾಂತ್ಯದ ರಸ್ತೆ ಪ್ರವಾಸ ಮತ್ತು ಪರಂಪರೆ ಸ್ಥಳಗಳು.",
            "Shares solo travel safety checklists, regional transit guides, and off-season destination notes.",
        ],
        "hard_negative": "Travel-size luggage zipper manufacturer discussing injection-molded polymer tolerances.",
    },
}

LOCATIONS = ["Bengaluru, India", "Mumbai, India", "Delhi, India", "Hyderabad, India", "Chennai, India", "Pune, India", None, None]
TIERS = [
    ("nano", 2_000, 10_000),
    ("micro", 10_001, 50_000),
    ("mid", 50_001, 250_000),
    ("macro", 250_001, 1_200_000),
]


@dataclass
class SyntheticCreator:
    id: str
    username: str
    platform: str
    platform_user_id: str
    full_name: str
    domain: str
    bio: str
    niche_tags: list[str]
    location: str | None
    follower_count: int
    following_count: int
    engagement_rate: float | None
    engagement_sample_size: int | None
    has_engagement_metrics: bool
    price_per_post: float | None
    price_currency: str | None
    has_pricing: bool
    verified_rate_minor_units: int | None
    is_hard_negative: bool
    is_sparse: bool
    is_stale: bool
    collected_at: str
    source: str
    is_synthetic: bool


def generate_synthetic_catalogue(
    size: int = 500,
    *,
    seed: int = DEFAULT_SEED,
) -> list[SyntheticCreator]:
    """Generate a deterministic, balanced synthetic creator catalogue."""
    rng = random.Random(seed + size)
    domain_keys = list(DOMAINS.keys())
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    creators: list[SyntheticCreator] = []

    for idx in range(size):
        domain = domain_keys[idx % len(domain_keys)]
        spec = DOMAINS[domain]
        platform = "youtube" if (idx // len(domain_keys)) % 2 == 0 else "instagram"
        tier_name, low_f, high_f = TIERS[idx % len(TIERS)]
        followers = rng.randint(low_f, high_f)
        following = rng.randint(50, 900)

        is_sparse = (idx % 10 == 9)
        is_hard_negative = (not is_sparse) and (idx % 13 == 12)
        is_multi_niche = (not is_sparse) and (not is_hard_negative) and (idx % 10 == 4)
        is_stale = (idx % 9 == 8)

        if is_sparse:
            bio = "Digital creator. Lifestyle updates."
            tags: list[str] = []
        elif is_hard_negative:
            bio = spec["hard_negative"]
            tags = [spec["tags"][0]]
        else:
            base_bio = spec["bios"][idx % len(spec["bios"])]
            if is_multi_niche:
                other_domain = domain_keys[(idx + 1) % len(domain_keys)]
                bio = f"{base_bio} Also shares {other_domain.replace('_', ' ')} perspectives."
                tags = list(dict.fromkeys([*spec["tags"][:2], DOMAINS[other_domain]["tags"][0]]))
            else:
                bio = base_bio
                tags = list(spec["tags"][:3])

        has_engagement = (idx % 5 != 0)
        engagement_rate = round(rng.uniform(1.2, 8.5), 2) if has_engagement else None
        sample_size = rng.randint(5, 20) if has_engagement else None

        has_verified_rate = (idx % 10 < 3)  # 30% have verified synthetic rates; 70% unknown
        if has_verified_rate:
            currency = "INR" if idx % 4 != 0 else "USD"
            rate_major = rng.randrange(5_000, 150_000, 2_500) if currency == "INR" else rng.randrange(200, 4_000, 100)
            rate_minor = int(rate_major * 100)
            price_per_post = float(rate_major)
        else:
            currency = None
            rate_minor = None
            price_per_post = None

        collected_dt = now - timedelta(days=rng.randint(45, 120) if is_stale else rng.randint(1, 20))
        creator_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"matchinfluence-synthetic-{seed}-{size}-{idx}"))
        plat_uid = f"SYNTH_{'UC' if platform == 'youtube' else 'IG'}_{size}_{idx:05d}"

        creators.append(
            SyntheticCreator(
                id=creator_uuid,
                username=f"synth_{domain[:4]}_{idx:05d}",
                platform=platform,
                platform_user_id=plat_uid,
                full_name=f"Synthetic {domain.replace('_', ' ').title()} Creator {idx:05d}",
                domain=domain,
                bio=bio,
                niche_tags=tags,
                location=LOCATIONS[idx % len(LOCATIONS)],
                follower_count=followers,
                following_count=following,
                engagement_rate=engagement_rate,
                engagement_sample_size=sample_size,
                has_engagement_metrics=has_engagement,
                price_per_post=price_per_post,
                price_currency=currency,
                has_pricing=has_verified_rate,
                verified_rate_minor_units=rate_minor,
                is_hard_negative=is_hard_negative,
                is_sparse=is_sparse,
                is_stale=is_stale,
                collected_at=collected_dt.isoformat(),
                source=GENERATOR_VERSION,
                is_synthetic=True,
            )
        )

    return creators


def catalogue_summary(creators: list[SyntheticCreator]) -> dict[str, Any]:
    domains: dict[str, int] = {}
    platforms: dict[str, int] = {}
    for c in creators:
        domains[c.domain] = domains.get(c.domain, 0) + 1
        platforms[c.platform] = platforms.get(c.platform, 0) + 1
    digest = hashlib.sha256(
        json.dumps([c.id for c in creators], separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "generator_version": GENERATOR_VERSION,
        "total": len(creators),
        "domains": domains,
        "platforms": platforms,
        "sparse_count": sum(1 for c in creators if c.is_sparse),
        "hard_negative_count": sum(1 for c in creators if c.is_hard_negative),
        "stale_count": sum(1 for c in creators if c.is_stale),
        "verified_rate_count": sum(1 for c in creators if c.has_pricing),
        "missing_engagement_count": sum(1 for c in creators if not c.has_engagement_metrics),
        "deterministic_ids_sha256": digest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-15F Synthetic Creator Catalogue Generator")
    parser.add_argument("--size", type=int, default=500)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    creators = generate_synthetic_catalogue(args.size, seed=args.seed)
    summary = catalogue_summary(creators)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({"summary": summary, "creators": [asdict(c) for c in creators]}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
