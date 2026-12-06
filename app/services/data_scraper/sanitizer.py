from app.services.llm import sanitize_untrusted_text


async def sanitize_profile_data(raw_bio: str, raw_tags: list[str]) -> dict:
    """Clean scraped profile text locally without sending it to a model."""
    tags = [sanitize_untrusted_text(tag, 50) for tag in raw_tags[:5]]
    return {
        "clean_bio": sanitize_untrusted_text(raw_bio, 800),
        "extracted_niche_tags": [tag for tag in tags if tag],
    }
