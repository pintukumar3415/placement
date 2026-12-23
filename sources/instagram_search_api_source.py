import re
from typing import List
from models.job import RawJob
from sources.linkedin_search_api_source import LinkedInSearchAPISource, _resolve_provider_chain
from sources.base_source import JobSourceAdapter

class InstagramSearchAPISource(JobSourceAdapter):
    name = "instagram_search_api"
    display_name = "Instagram Hashtag Job Discovery"

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        source = LinkedInSearchAPISource()
        results = []
        for term in keywords[:3]:
            query = f'site:instagram.com "{term}" "{country}" (hiring OR fresher OR intern)'
            for provider, key in _resolve_provider_chain():
                items = await (source._search_serper(key, query) if provider == "serper" else source._search_tavily(key, query))
                if items is None:
                    continue
                for item in items:
                    url = item.get("url") or item.get("link")
                    if not url:
                        continue
                    snippet = item.get("content") or item.get("snippet") or ""
                    results.append(RawJob(title=item.get("title") or "Instagram job lead",
                        company="Unverified social lead", source_platform=self.display_name,
                        source_url=url, description=snippet,
                        raw_metadata={"external_links": re.findall(r"https://[^\s<>]+", snippet)}))
                break
        return results

    async def health_check(self) -> bool:
        return bool(_resolve_provider_chain())
