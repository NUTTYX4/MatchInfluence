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
