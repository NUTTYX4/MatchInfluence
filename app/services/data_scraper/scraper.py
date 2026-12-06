import logging
import re
import unicodedata
from typing import Dict

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.ai import AIEngine
from app.services.data_scraper.sanitizer import sanitize_profile_data
from app.services.data_service import DataIngestionService
from app.services.llm import sanitize_untrusted_text

logger = logging.getLogger(__name__)


def _safe_str(text: str, max_len: int = 1000) -> str:
    """Normalize UTF-8 text (NFKC) preserving international scripts (Kannada, Hindi, Latin accents)."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", str(text))
    # Strip supplementary-plane emoji and non-printable control chars while preserving UTF-8 scripts
    stripped = re.sub(r"[\U00010000-\U0010ffff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", normalized)
    return sanitize_untrusted_text(stripped, max_len=max_len)


class IngestionScraperEngine:
    @staticmethod
    async def fetch_youtube_profile(target_id: str) -> Dict:
        """Fetch verified YouTube channel profile from YouTube Data API v3."""
        if not settings.YOUTUBE_API_KEY:
            raise ValueError("YOUTUBE_API_KEY is not configured.")

        clean_target = sanitize_untrusted_text(target_id, max_len=128)
        if not clean_target:
            raise ValueError("Invalid YouTube target identifier.")

        timeout = httpx.Timeout(20.0, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            channel_id = clean_target
            if not (clean_target.startswith("UC") and len(clean_target) == 24):
                search_url = "https://www.googleapis.com/youtube/v3/search"
                resp = await client.get(
                    search_url,
                    params={
                        "part": "snippet",
                        "type": "channel",
                        "q": clean_target,
                        "maxResults": "1",
                        "key": settings.YOUTUBE_API_KEY,
                    },
                )
                resp.raise_for_status()
                items = resp.json().get("items") or []
                if not items:
                    raise ValueError(f"No YouTube channel found for query: {clean_target}")
                channel_id = items[0]["id"]["channelId"]

            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={
                    "part": "snippet,statistics",
                    "id": channel_id,
                    "key": settings.YOUTUBE_API_KEY,
                },
            )
            resp.raise_for_status()
            items = resp.json().get("items") or []
            if not items:
                raise ValueError(f"No YouTube channel found for ID: {channel_id}")

            item = items[0]
            snippet = item["snippet"]
            stats = item["statistics"]
            video_count = max(int(stats.get("videoCount", 0) or 0), 0)
            view_count = max(int(stats.get("viewCount", 0) or 0), 0)
            avg_views = (view_count // video_count) if video_count > 0 else None

            raw_handle = snippet.get("customUrl") or snippet.get("title") or channel_id
            username = _safe_str(raw_handle.lstrip("@"), max_len=100) or channel_id

            return {
                "username": username,
                "platform_user_id": channel_id,
                "full_name": _safe_str(snippet.get("title", username), max_len=200),
                "platform": "youtube",
                "profile_url": f"https://youtube.com/channel/{channel_id}",
                "follower_count": max(int(stats.get("subscriberCount", 0) or 0), 0),
                "following_count": 0,
                "total_likes": 0,
                "total_comments": 0,
                "has_engagement_metrics": False,  # Channel stats API lacks likes/comments
                "engagement_period_days": None,
                "avg_views": avg_views,
                "post_count": video_count,
                "bio": _safe_str(snippet.get("description", ""), max_len=1500),
                "recent_posts": "",
                "niche_tags": [],
                "source": "youtube_api",
            }

    @staticmethod
    async def fetch_instagram_profile(username: str) -> Dict:
        """Fetch verified Instagram profile from Apify."""
        if not settings.APIFY_TOKEN:
            raise ValueError("APIFY_TOKEN is not configured.")

        clean_username = re.sub(r"[^a-zA-Z0-9._]", "", (username or "").replace("@", "").strip())
        if not clean_username:
            raise ValueError("Invalid Instagram username.")

        url = f"{settings.APIFY_INSTAGRAM_URL}?token={settings.APIFY_TOKEN}"
        timeout = httpx.Timeout(60.0, connect=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json={"usernames": [clean_username]})
            response.raise_for_status()
            data = response.json()

        if not isinstance(data, list) or len(data) == 0:
            raise HTTPException(status_code=404, detail=f"Instagram profile '{clean_username}' not found.")

        user_info = data[0]
        latest_posts = user_info.get("latestPosts") or []
        measured_posts = [
            post for post in latest_posts if isinstance(post, dict)
            and all(type(post.get(field)) is int and post[field] >= 0 for field in ("likesCount", "commentsCount"))
        ]
        total_likes = sum(post["likesCount"] for post in measured_posts)
        total_comments = sum(post["commentsCount"] for post in measured_posts)

        resolved_username = _safe_str(user_info.get("username") or clean_username, max_len=100)
        platform_user_id = str(user_info.get("id") or "").strip() or None

        return {
            "username": resolved_username,
            "platform_user_id": platform_user_id,
            "platform": "instagram",
            "profile_url": user_info.get("url") or f"https://instagram.com/{resolved_username}",
            "follower_count": max(int(user_info.get("followersCount") or 0), 0),
            "following_count": max(int(user_info.get("followsCount") or 0), 0),
            "post_count": max(int(user_info.get("postsCount") or 0), 0),
            "total_likes": total_likes,
            "total_comments": total_comments,
            "has_engagement_metrics": bool(measured_posts),
            "engagement_sample_size": len(measured_posts) or None,
            "full_name": _safe_str(user_info.get("fullName") or resolved_username, max_len=200),
            "bio": _safe_str(user_info.get("biography") or "", max_len=1500),
            "niche_tags": [],
            "source": "apify_instagram",
        }

    @staticmethod
    async def coordinate_live_ingestion(
        db: AsyncSession,
        target_id: str,
        platform: str,
        force_refresh: bool = False,
    ) -> str:
        norm_platform = (platform or "").strip().lower()
        if norm_platform == "youtube":
            raw_data = await IngestionScraperEngine.fetch_youtube_profile(target_id)
        elif norm_platform == "instagram":
            raw_data = await IngestionScraperEngine.fetch_instagram_profile(target_id)
        else:
            raise ValueError(f"Unsupported platform: {platform}")

        sanitized = await sanitize_profile_data(
            raw_bio=raw_data.get("bio", ""),
            raw_tags=raw_data.get("niche_tags", []),
        )
        raw_data["bio"] = sanitize_untrusted_text(sanitized.get("clean_bio") or raw_data["bio"], max_len=1500)
        raw_data["niche_tags"] = [
            sanitize_untrusted_text(t, max_len=64)
            for t in (sanitized.get("extracted_niche_tags") or raw_data["niche_tags"])
            if str(t).strip()
        ][:10]

        semantic_document = (
            f"Platform: {raw_data['platform']} | Bio: {raw_data['bio']} | "
            f"Niche: {', '.join(raw_data['niche_tags'])} | Recent Posts: {raw_data.get('recent_posts', '')}"
        )
        # Never fall back to a zero vector; invalid embeddings raise and abort ingestion cleanly
        embedding = await AIEngine.get_embedding(semantic_document)
        influencer = await DataIngestionService.save_influencer(
            db, raw_data, embedding, force_refresh=force_refresh
        )
        return str(influencer.id)
