import re


_GENERAL_TERMS = frozenset("and the for with content creators creator influencer influencers lifestyle media social videos reviews".split())
_TOPICAL_COSINE = 0.24
_SEMANTIC_ONLY_COSINE = 0.48


def topic_words(text: str) -> set[str]:
    words = set()
    for term in re.findall(r"[^\W\d_]{2,}", text.casefold()):
        if term in _GENERAL_TERMS:
            continue
        if term == "tech":
            term = "technology"
        elif len(term) > 5 and term.endswith("ies"):
            term = term[:-3] + "y"
        elif len(term) > 4 and term.endswith("s") and not term.endswith("ss"):
            term = term[:-1]
        words.add(term)
    return words


def profile_relevance(
    niche: str, bio: str | None, tags: list[str] | None, recent_posts: str | None, cosine: float,
    *, semantic_floor: float = _SEMANTIC_ONLY_COSINE,
) -> tuple[str, ...] | None:
    """Return supported topical words, or reject a profile with insufficient evidence."""
    description = " ".join([bio or "", *(tags or []), recent_posts or ""])
    words = topic_words(description)
    if len(words) < 2:
        return None
    overlap = topic_words(niche) & words
    if overlap and cosine >= _TOPICAL_COSINE:
        return tuple(sorted(overlap))
    if cosine >= semantic_floor:
        return ()
    return None


def adaptive_profile_relevance(
    niche: str,
    bio: str | None,
    tags: list[str] | None,
    recent_posts: str | None,
    topical_cosine: float,
    context_cosine: float,
    *,
    semantic_floor: float = 0.46,
) -> tuple[str, ...] | None:
    """
    Adaptive relevance gate (CP-15X):
    - Multi-word niches require either >=2 overlapping domain terms or single-term overlap
      corroborated by context semantic similarity (prevents polysemous single-word false
      positives such as 'rail freight' for 'rail trips' or 'solar flare' for 'solar power').
    - Zero-overlap paraphrases & multilingual profiles qualify via corroborated semantic floor.
    """
    description = " ".join([bio or "", *(tags or []), recent_posts or ""])
    words = topic_words(description)
    if len(words) < 2:
        return None

    niche_terms = topic_words(niche)
    overlap = niche_terms & words
    if overlap:
        multi_or_single_niche = len(overlap) >= 2 or len(niche_terms) <= 1
        if multi_or_single_niche:
            if topical_cosine >= _TOPICAL_COSINE and context_cosine >= 0.20:
                return tuple(sorted(overlap))
        else:
            if (topical_cosine >= 0.34 and context_cosine >= 0.28) or topical_cosine >= 0.42:
                return tuple(sorted(overlap))
    if topical_cosine >= semantic_floor and context_cosine >= 0.30:
        return ()
    return None
