import asyncio
from typing import List

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.date_utils import parse_posting_date
from utils.logger import get_logger
from utils.text_utils import strip_html

logger = get_logger("sources.ashby")


class AshbySource(JobSourceAdapter):
    name = "ashby"
    display_name = "Ashby Public Boards"

    async def _fetch_board(self, company: str, slug: str, country: str) -> List[RawJob]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        data = await http_client.get_json(url)
        if not isinstance(data, dict) or "jobs" not in data:
            return []

        results: List[RawJob] = []
        for item in data.get("jobs", []):
            loc = item.get("location") or "Not Specified"
            if country.lower() == "india" and not any(
                k in loc.lower() for k in ["india", "kolkata", "kochi", "ahmedabad", "mysuru", "mangaluru", "mangalore", "worldwide", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "chennai", "delhi", "noida", "gurgaon", "gurugram", "remote"]
            ):
                continue

            pub_raw = item.get("publishedAt") or ""
            posted_at = parse_posting_date(pub_raw)
            job_url = item.get("jobUrl") or ""
            apply_url = item.get("applyUrl") or job_url
            desc = strip_html(item.get("descriptionPlain") or item.get("descriptionHtml") or "")

            results.append(
                RawJob(
                    job_id=str(item.get("id", "")),
                    title=(item.get("title") or "").strip(),
                    company=company,
                    location=loc,
                    work_mode="Remote" if item.get("isRemote") else "Onsite / Hybrid",
                    job_type=item.get("employmentType") or "Full-Time",
                    description=desc,
                    source_platform=self.display_name,
                    source_url=job_url,
                    apply_url=apply_url,
                    posted_at=posted_at,
                    posted_raw=pub_raw,
                    is_mnc_direct=True,
                )
            )
        return results

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        companies_cfg = load_companies()
        boards = companies_cfg.get("public_ats_boards", {}).get("ashby", [])
        tasks = [self._fetch_board(b["company"], b["slug"], country) for b in boards]
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        jobs: List[RawJob] = []
        for batch in batches:
            if isinstance(batch, list):
                jobs.extend(batch)
        logger.info(f"Ashby fetched {len(jobs)} candidate jobs across {len(boards)} boards.")
        return jobs

    async def health_check(self) -> bool:
        data = await http_client.get_json("https://api.ashbyhq.com/posting-api/job-board/linear")
        return isinstance(data, dict) and "jobs" in data
