from typing import List
from config.settings import get_settings
from models.job import RawJob
from sources.instagram_search_api_source import InstagramSearchAPISource
from utils.logger import get_logger

logger = get_logger("agents.instagram_discovery")

class InstagramDiscoveryAgent:
    """Agent 12: Discovers tech job opportunities from public Instagram posts."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def run(self) -> List[RawJob]:
        source = InstagramSearchAPISource()
        if not await source.health_check():
            logger.info("InstagramDiscoveryAgent skipped: SEARCH_API_KEY not set.")
            return []

        keywords = ["software engineer", "python developer", "data scientist", "data analyst", "ai intern"]
        try:
            jobs = await source.fetch_jobs(keywords=keywords, country=self.settings.COUNTRY)
            logger.info(f"InstagramDiscoveryAgent discovered {len(jobs)} Instagram jobs.")
            return jobs
        except Exception as exc:
            logger.warning(f"InstagramDiscoveryAgent error: {exc}")
            return []
