import asyncio
from typing import List

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.date_utils import parse_posting_date
from utils.logger import get_logger
from utils.text_utils import strip_html

logger = get_logger("sources.lever")


class LeverSource(JobSourceAdapter):
    name = "lever"
    display_name = "Lever Public Boards"

    async def _fetch_board(self, company: str, slug: str, country: str) -> List[RawJob]:
        url = f"https://api.lever.co/v0/postings/{slug}"
        data = await http_client.get_json(url, params={"mode": "json"})
        if not isinstance(data, list):
            return []

        results: List[RawJob] = []
        for item in data:
            cats = item.get("categories") or {}
            loc = cats.get("location") or "Not Specified"
            if country.lower() == "india" and not any(
                k in loc.lower() for k in ["india", "kolkata", "kochi", "ahmedabad", "mysuru", "mangaluru", "mangalore", "worldwide", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "delhi", "ncr", "gurgaon", "gurugram", "noida", "chennai", "remote"]
            ):
                continue

            created_raw = str(item.get("createdAt") or "")
            posted_at = parse_posting_date(created_raw)
            hosted_url = item.get("hostedUrl") or ""
            apply_url = item.get("applyUrl") or hosted_url
            sections = [item.get("descriptionPlain") or item.get("description") or ""]
            for section in item.get("lists") or []:
                if isinstance(section, dict):
                    sections.extend([section.get("text") or "", section.get("content") or ""])
            sections.append(item.get("additionalPlain") or item.get("additional") or "")
            desc = "\n".join(strip_html(part) for part in sections if isinstance(part, str) and part)

            results.append(
                RawJob(
                    job_id=str(item.get("id", "")),
                    title=(item.get("text") or "").strip(),
                    company=company,
                    location=loc,
                    work_mode=item.get("workplaceType") or ("Remote" if "remote" in loc.lower() else "Onsite / Hybrid"),
                    job_type=cats.get("commitment") or "Full-Time",
                    description=desc,
                    source_platform=self.display_name,
                    source_url=hosted_url,
                    apply_url=apply_url,
                    posted_at=posted_at,
                    posted_raw=created_raw,
                    is_mnc_direct=True,
                )
            )
        return results

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        companies_cfg = load_companies()
        boards = companies_cfg.get("public_ats_boards", {}).get("lever", [])
        tasks = [self._fetch_board(b["company"], b["slug"], country) for b in boards]
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        jobs: List[RawJob] = []
        for batch in batches:
            if isinstance(batch, list):
                jobs.extend(batch)
        logger.info(f"Lever fetched {len(jobs)} candidate jobs across {len(boards)} boards.")
        return jobs

    async def health_check(self) -> bool:
        data = await http_client.get_json("https://api.lever.co/v0/postings/cred?mode=json")
        return isinstance(data, list)
