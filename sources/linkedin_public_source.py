from typing import List
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.date_utils import parse_posting_date
from utils.logger import get_logger

logger = get_logger("sources.linkedin_public")


class LinkedInPublicSource(JobSourceAdapter):
    """
    Discovers recent jobs from LinkedIn's public guest job search endpoint
    (r604800 = last seven days). Gracefully skips if rate-limited.
    """

    name = "linkedin_public"
    display_name = "LinkedIn Public Job Search"

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        query_terms = keywords[:4] if keywords else ["Software Engineer", "Generative AI Engineer", "Full Stack Developer"]
        results: List[RawJob] = []

        for term in query_terms:
            url = (
                "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                f"?keywords={quote_plus(term)}&location={quote_plus(country)}&f_TPR=r604800&f_E=1,2"
            )
            status, _, html = await http_client.get_text(url)
            if status != 200 or not html:
                logger.debug(f"LinkedIn public search returned status {status} for '{term}'")
                continue

            soup = BeautifulSoup(html, "lxml")
            cards = soup.select("li")
            for card in cards[:15]:
                title_el = card.select_one("h3.base-search-card__title")
                company_el = card.select_one("h4.base-search-card__subtitle")
                loc_el = card.select_one("span.job-search-card__location")
                link_el = card.select_one("a.base-card__full-link")
                time_el = card.select_one("time")

                if not (title_el and company_el and link_el):
                    continue

                href = (link_el.get("href") or "").split("?")[0]
                posted_raw = (time_el.get("datetime") or time_el.get_text(strip=True)) if time_el else ""
                posted_at = parse_posting_date(posted_raw)
                job_id = href.rstrip("/").split("-")[-1] if href else ""

                results.append(
                    RawJob(
                        job_id=job_id,
                        title=title_el.get_text(strip=True),
                        company=company_el.get_text(strip=True),
                        location=loc_el.get_text(strip=True) if loc_el else country,
                        description="",  # Enriched during verification/cross-verification
                        source_platform="LinkedIn Jobs",
                        source_url=href,
                        apply_url=href,
                        posted_at=posted_at,
                        posted_raw=posted_raw,
                    )
                )

        logger.info(f"LinkedIn Public fetched {len(results)} candidate jobs.")
        return results

    async def health_check(self) -> bool:
        status, _, _ = await http_client.get_text(
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=Software+Engineer&location=India"
        )
        return status == 200
