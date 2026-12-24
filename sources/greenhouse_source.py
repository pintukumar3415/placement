import asyncio
from typing import List

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.date_utils import parse_posting_date
from utils.logger import get_logger
from utils.text_utils import strip_html

logger = get_logger("sources.greenhouse")


class GreenhouseSource(JobSourceAdapter):
    name = "greenhouse"
    display_name = "Greenhouse Public Boards"

    async def _fetch_board(self, company: str, slug: str, country: str) -> List[RawJob]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        data = await http_client.get_json(url, params={"content": "true"})
        if not data or "jobs" not in data:
            return []

        results: List[RawJob] = []
        for item in data.get("jobs", []):
            loc = (item.get("location") or {}).get("name", "") or "Not Specified"
            if country.lower() == "india" and not any(
                k in loc.lower() for k in ["india", "kolkata", "kochi", "ahmedabad", "mysuru", "mangaluru", "mangalore", "worldwide", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "delhi", "ncr", "gurgaon", "gurugram", "noida", "chennai", "remote"]
            ):
                continue

            updated_raw = item.get("first_published") or item.get("published_at") or ""
            posted_at = parse_posting_date(updated_raw)
            apply_url = item.get("absolute_url") or ""
            desc = strip_html(item.get("content") or "")

            results.append(
                RawJob(
                    job_id=str(item.get("id", "")),
                    title=item.get("title", "").strip(),
                    company=company,
                    location=loc,
                    work_mode="Remote" if "remote" in loc.lower() else "Onsite / Hybrid",
                    description=desc,
                    source_platform=self.display_name,
                    source_url=apply_url,
                    apply_url=apply_url,
                    posted_at=posted_at,
                    posted_raw=updated_raw,
                    raw_metadata={"last_updated_hint": item.get("updated_at") or ""},
                    is_mnc_direct=True,
                )
            )
        return results

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        companies_cfg = load_companies()
        boards = companies_cfg.get("public_ats_boards", {}).get("greenhouse", [])
        tasks = [self._fetch_board(b["company"], b["slug"], country) for b in boards]
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        jobs: List[RawJob] = []
        for batch in batches:
            if isinstance(batch, list):
                jobs.extend(batch)
        logger.info(f"Greenhouse fetched {len(jobs)} candidate jobs across {len(boards)} boards.")
        return jobs

    async def health_check(self) -> bool:
        for slug in ("stripe", "databricks", "cloudflare", "razorpay"):
            data = await http_client.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
            if isinstance(data, dict) and "jobs" in data:
                return True
        return False
