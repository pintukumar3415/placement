from typing import List

from config.settings import get_settings, load_job_roles
from models.job import RawJob
from sources.linkedin_search_api_source import LinkedInSearchAPISource
from utils.logger import get_logger

logger = get_logger("agents.linkedin_discovery")


class LinkedInDiscoveryAgent:
    """
    Dedicated Agent 11: Specialized agent that independently discovers fresher and
    entry-level job opportunities and public posts on LinkedIn via Search API.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.roles_cfg = load_job_roles()

    async def run(self) -> List[RawJob]:
        source = LinkedInSearchAPISource()
        if not await source.health_check():
            logger.info("LinkedInDiscoveryAgent skipped: SEARCH_API_KEY not set.")
            return []

        # Update keywords to include data roles
        keywords = (
            self.roles_cfg.get("software_engineering", [])[:2] + 
            self.roles_cfg.get("artificial_intelligence", [])[:2] + 
            ["Data Scientist", "Data Analyst"]
        )
        try:
            jobs = await source.fetch_jobs(keywords=keywords, country=self.settings.COUNTRY)
            logger.info(f"LinkedInDiscoveryAgent discovered {len(jobs)} LinkedIn jobs.")
            return jobs
        except Exception as exc:
            logger.warning(f"LinkedInDiscoveryAgent encountered an error: {exc}")
            return []
