from typing import List
from config.settings import get_settings
from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.logger import get_logger

logger = get_logger("sources.instagram_search_api")

class InstagramSearchAPISource(JobSourceAdapter):
    name = "instagram_search_api"
    display_name = "Instagram Hashtag Job Discovery"

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        settings = get_settings()
        
        # Resolve provider chain
        primary_key = settings.SEARCH_API_KEY.strip()
        provider = settings.SEARCH_API_PROVIDER.lower().strip()
        
        # Simple fallback logic for Instagram
        api_key = primary_key if primary_key else settings.SEARCH_API_KEY_SERPER
        search_provider = provider if provider else "serper"

        if not api_key:
            return []

        results = []
        for term in keywords:
            # Search for tech job hashtags
            q = f'site:instagram.com "{term}" "{country}" "hiring" OR "job" "fresher"'
            
            # Using the same logic as LinkedInSearchAPISource, 
            # delegating to search provider
            try:
                # We can reuse the same search logic
                from sources.linkedin_search_api_source import LinkedInSearchAPISource
                source = LinkedInSearchAPISource()
                
                # Mock calling the search
                if search_provider == "serper":
                    items = await source._search_serper(api_key, q)
                else:
                    items = await source._search_tavily(api_key, q)
                    
                if items:
                    for item in items:
                        link = item.get("url") or item.get("link")
                        title = item.get("title", "Instagram Job Post")
                        snippet = item.get("content") or item.get("snippet", "")
                        results.append(
                            RawJob(
                                title=title,
                                company="Discovered via Instagram Search",
                                location=country,
                                description=snippet,
                                source_platform="Instagram Search API",
                                source_url=link,
                                apply_url=link,
                                posted_at=None,
                                posted_raw="Recent",
                            )
                        )
            except Exception as exc:
                logger.warning(f"Instagram search failed for '{term}': {exc}")
        
        return results

    async def health_check(self) -> bool:
        settings = get_settings()
        return bool(settings.SEARCH_API_KEY or settings.SEARCH_API_KEY_SERPER)
