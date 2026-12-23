from typing import List, Optional, Tuple
import re

from config.settings import get_settings
from models.job import RawJob
from sources.base_source import JobSourceAdapter
from utils.logger import get_logger

logger = get_logger("sources.linkedin_search_api")


def _resolve_provider_chain() -> List[Tuple[str, str]]:
    """
    Build the ordered provider chain: primary provider first, then backup keys.
    Returns a list of (provider, api_key) tuples, deduplicated.
    """
    settings = get_settings()
    chain: List[Tuple[str, str]] = []

    primary_key = settings.SEARCH_API_KEY.strip()
    primary_provider = settings.SEARCH_API_PROVIDER.lower().strip()
    if primary_key and primary_provider in ("tavily", "serper"):
        chain.append((primary_provider, primary_key))
    elif primary_key:
        # Key set without a valid provider; assume Tavily format if it starts with tvly-
        chain.append(("tavily" if primary_key.startswith("tvly-") else "serper", primary_key))

    backup_tavily = settings.SEARCH_API_KEY_TAVILY.strip()
    if backup_tavily and ("tavily", backup_tavily) not in chain:
        chain.append(("tavily", backup_tavily))

    backup_serper = settings.SEARCH_API_KEY_SERPER.strip()
    if backup_serper and ("serper", backup_serper) not in chain:
        chain.append(("serper", backup_serper))

    return chain


class LinkedInSearchAPISource(JobSourceAdapter):
    """
    Dedicated source adapter using Search APIs (Tavily primary, Serper backup)
    to discover recent LinkedIn job postings and public referral/hiring posts.
    Automatically fails over to the next provider if the primary one errors.
    """

    name = "linkedin_search_api"
    display_name = "LinkedIn Search API Discovery"

    async def _search_tavily(self, api_key: str, query: str) -> Optional[list]:
        import httpx
        url = "https://api.tavily.com/search"
        payload = {
            "api_key": api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": 10,
            "include_answer": False,
            "days": 3,
        }
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    logger.warning(f"Tavily search returned HTTP {resp.status_code}.")
                    return None
                return resp.json().get("results", [])
        except Exception as exc:
            logger.warning(f"Tavily search failed: {exc}")
            return None

    async def _search_serper(self, api_key: str, query: str) -> Optional[list]:
        import httpx
        url = "https://google.serper.dev/search"
        payload = {"q": query, "num": 10, "gl": "in", "tbs": "qdr:d3"}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                )
                if resp.status_code != 200:
                    logger.warning(f"Serper search returned HTTP {resp.status_code}.")
                    return None
                return resp.json().get("organic", [])
        except Exception as exc:
            logger.warning(f"Serper search failed: {exc}")
            return None

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        chain = _resolve_provider_chain()
        if not chain:
            logger.debug("No Search API keys configured; skipping LinkedIn Search API source.")
            return []

        query_terms = keywords[:5] if keywords else [
            "Software Engineer fresher",
            "Full Stack Developer fresher",
            "AI Engineer fresher",
            "Python Developer fresher",
        ]

        results: List[RawJob] = []

        for term in query_terms:
            q = f'(site:linkedin.com/jobs/view OR site:linkedin.com/posts) "{term}" "{country}" (fresher OR "entry level" OR intern)'

            items: Optional[list] = None
            used_provider = ""
            # Failover: try each provider in the chain until one succeeds
            for provider, api_key in chain:
                if provider == "tavily":
                    items = await self._search_tavily(api_key, q)
                elif provider == "serper":
                    items = await self._search_serper(api_key, q)
                if items is not None:
                    used_provider = provider
                    break

            if items is None:
                continue  # all providers failed for this term

            for item in items:
                link = item.get("url", "") if used_provider == "tavily" else item.get("link", "")
                title = item.get("title", "").replace(" | LinkedIn", "").strip()
                snippet = item.get("content", "") if used_provider == "tavily" else item.get("snippet", "")
                if not link or not title:
                    continue
                results.append(
                    RawJob(
                        title=title,
                        company="Discovered via LinkedIn Search",
                        location=country,
                        description=snippet,
                        source_platform="LinkedIn Search API",
                        source_url=link,
                        apply_url="",
                        raw_metadata={"external_links": re.findall(r"https://[^\s<>]+", snippet)},
                        posted_at=None,
                        posted_raw="Recent",
                    )
                )

        logger.info(f"LinkedInSearchAPISource fetched {len(results)} candidate jobs.")
        return results

    async def health_check(self) -> bool:
        return bool(_resolve_provider_chain())
